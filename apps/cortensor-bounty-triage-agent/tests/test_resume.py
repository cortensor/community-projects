import asyncio
import json
from copy import deepcopy

import httpx
import pytest

import triage_queue as q

REPO = "Feel-ix-343/markdown-oxide"


def example():
    return q.load_records(q.ROOT / "overlap")[0]


def test_recover_after_timeline_timeout(tmp_path, monkeypatch):
    saved = example()
    live = deepcopy(saved)
    audit = live.pop("timeline")
    live["runtime"]["session_id"] = "private"
    live["issue"]["body_preview"] = "private"

    async def turn(*args):
        return live

    def offline(*args):
        raise TimeoutError()

    monkeypatch.setattr(q, "run_triage_with_details", turn)
    monkeypatch.setattr(q, "fetch_timeline", offline)
    old = tmp_path / "interrupted"
    rows, errors = asyncio.run(q.collect(REPO, [418], old, True))
    assert errors and not rows
    path = old / "issue-418.pending"
    assert "private" not in path.read_text()
    with pytest.raises(ValueError):
        q.load_records(old)

    monkeypatch.setattr(q, "run_triage_with_details", None)
    monkeypatch.setattr(q, "fetch_github_issue", lambda *args: saved["issue"])
    monkeypatch.setattr(q, "fetch_timeline", lambda *args: audit)
    new = tmp_path / "recovered"
    rows, errors = asyncio.run(q.collect(REPO, [418], new, True, old))
    assert not errors and rows == [saved]
    assert q.rank(q.load_records(new))[0]["action"] == "Coordinate"
    assert path.exists() and not list(new.glob("*.pending"))


@pytest.mark.parametrize(
    "key,changed",
    [
        ("assignees", ["new"]),
        ("state", "closed"),
        ("title", "Changed"),
        ("updated_at", "newer"),
        ("labels", ["bug"]),
        ("comments", 2),
    ],
)
def test_changed_snapshot_is_not_reused(key, changed, monkeypatch):
    fresh = example()["issue"]
    fresh[key] = changed
    monkeypatch.setattr(q, "fetch_github_issue", lambda *args: fresh)
    assert q.reusable_record(q.ROOT / "overlap", REPO, 418) is None


def test_bad_prior_report_cannot_trigger_lookup(tmp_path, monkeypatch):
    data = example()
    data["raw_llm_reply"] = "{}"
    (tmp_path / "issue-418.pending").write_text(json.dumps(data))
    monkeypatch.setattr(q, "fetch_github_issue", None)
    with pytest.raises(ValueError):
        q.reusable_record(tmp_path, REPO, 418)


def test_latest_timeline_wins_without_inventing_another_inference():
    old = example()
    fresh = deepcopy(old)
    fresh["timeline"].update(checked_at="2026-12-18T13:00:00Z", references=[])
    for pair in ([old, fresh], [fresh, old]):
        row = q.rank(pair)[0]
        assert not row["history"]
        assert row["action"] == "Investigate"
        assert row["run_id"] == old["runtime"]["turns"][-1]["run_id"]


def test_unfinished_directory_does_not_become_history(tmp_path):
    (tmp_path / ".in-progress").touch()
    (tmp_path / "issue-418.json").write_text(json.dumps(example()))
    with pytest.raises(ValueError, match="Unfinished"):
        q.load_records(tmp_path)


@pytest.mark.parametrize(
    "host,status,headers,stop",
    [
        ("api.github.com", 429, {"Retry-After": "60"}, True),
        (
            "api.github.com",
            403,
            {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"},
            True,
        ),
        ("api.github.com", 403, {"Retry-After": "90"}, True),
        ("api.github.com", 403, {}, False),
        ("model.example", 429, {}, False),
    ],
)
def test_batch_quota_boundary(tmp_path, monkeypatch, host, status, headers, stop):
    calls = []

    async def turn(repo, n):
        calls.append(n)
        if n == 418:
            return example()
        raise TimeoutError()

    def limited(*args):
        request = httpx.Request("GET", f"https://{host}/private-detail")
        httpx.Response(status, request=request, headers=headers).raise_for_status()

    monkeypatch.setattr(q, "run_triage_with_details", turn)
    monkeypatch.setattr(q, "fetch_timeline", limited)
    folder = tmp_path / "batch"
    rows, errors = asyncio.run(q.collect(REPO, [418, 274, 274, 9], folder, True))
    assert not rows and [e["number"] for e in errors] == [418, 274, 9]
    assert calls == ([418] if stop else [418, 274, 9])
    assert (folder / "issue-418.pending").exists()
    log = (folder / "manual-review.txt").read_text()
    assert "private-detail" not in log
    assert ("GitHub rate limit" in log) == stop
    if stop:
        assert errors[1]["error"] == "Deferred"
        if "Retry-After" in headers:
            assert headers["Retry-After"] + " seconds" in errors[0]["reason"]
        if "X-RateLimit-Reset" in headers:
            assert "2027-01-15T08:00:00+00:00" in errors[0]["reason"]
