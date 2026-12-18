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
def test_changed_snapshot_is_not_reused(key, changed, monkeypatch, tmp_path):
    fresh = example()["issue"]
    fresh[key] = changed
    monkeypatch.setattr(q, "fetch_github_issue", lambda *args: fresh)
    pending = tmp_path / "issue-418.pending"
    assert q.reusable_record(q.ROOT / "overlap", REPO, 418, pending=pending) is None
    assert not pending.exists()


def test_resume_does_not_reuse_a_replaced_comment(monkeypatch):
    current = next(
        d for d in q.load_records(q.ROOT / "workflow") if d["issue"]["issue_number"] == 1256
    )
    issue = current["issue"]
    issue["discussion"] = {"latest": 44, "assignee": 44}
    monkeypatch.setattr(q, "fetch_github_issue", lambda *args: issue)
    assert q.reusable_record(q.ROOT / "workflow", issue["repo"], 1256) is None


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


@pytest.mark.parametrize(
    "previous,current,expected",
    [("closed", "open", "Coordinate"), ("open", "closed", "Investigate")],
)
def test_resumed_timeline_can_postdate_another_inference(previous, current, expected):
    resumed = example()
    newer = deepcopy(resumed)
    newer["runtime"]["fetched_at"] = "2026-12-17T17:11:00Z"
    newer["runtime"]["turns"][-1]["run_id"] = "second-run"
    newer["timeline"]["checked_at"] = "2026-12-17T17:12:00Z"
    newer["timeline"]["references"][0]["state"] = previous
    resumed["timeline"]["references"][0]["state"] = current
    for pair in ([resumed, newer], [newer, resumed]):
        row = q.rank(pair)[0]
        assert row["action"] == expected
        assert row["timeline"] == resumed["timeline"]
        assert row["run_id"] == "second-run" and len(row["history"]) == 1
        assert newer["timeline"]["references"][0]["state"] == previous


def test_stale_timeline_does_not_override_a_later_issue_observation():
    earlier = example()
    later = deepcopy(earlier)
    later.pop("timeline")
    later["runtime"]["fetched_at"] = "2026-12-17T17:13:00Z"
    later["runtime"]["turns"][-1]["run_id"] = "second-run"
    row = q.rank([earlier, later])[0]
    assert "timeline" not in row and row["action"] == "Investigate"


def test_conflicting_checks_are_rejected_even_after_a_later_refresh():
    first = example()
    other = deepcopy(first)
    other["timeline"]["references"] = []
    latest = deepcopy(first)
    latest["timeline"]["checked_at"] = "2026-12-17T17:15:00Z"
    for records in ([latest, first, other], [first, other, latest]):
        with pytest.raises(ValueError, match="Ambiguous timelines"):
            q.rank(records)


@pytest.mark.parametrize(
    "code,status,hint",
    [
        ("AUTH_ERROR", 401, "OPENMINION_API_KEY"),
        ("RATE_LIMITED", 429, "quota"),
        ("PROVIDER_ERROR", 503, "unavailable"),
    ],
)
def test_provider_failure_preserves_reusable_work(
    tmp_path, monkeypatch, code, status, hint
):
    from agent import ProviderError

    calls = []
    saved = example()

    async def blocked(repo, n):
        calls.append(n)
        raise ProviderError(
            "private detail", code=code, details={"status_code": status}
        )

    monkeypatch.setattr(q, "run_triage_with_details", blocked)
    monkeypatch.setattr(q, "fetch_github_issue", lambda *args: saved["issue"])
    monkeypatch.setattr(q, "fetch_timeline", lambda *args: saved["timeline"])
    folder = tmp_path / "resumed"
    rows, errors = asyncio.run(
        q.collect(REPO, [17, 418, 19], folder, True, q.ROOT / "overlap")
    )
    assert calls == [17] and rows == [saved]
    assert [e["error"] for e in errors] == ["ProviderError", "Deferred"]
    assert all(hint in e["reason"] for e in errors)
    assert "private detail" not in (folder / "manual-review.txt").read_text()


def test_issue_specific_error_does_not_pause_other_issues(tmp_path, monkeypatch):
    from agent import ProviderError

    async def run(repo, n):
        if n == 17:
            raise ProviderError("invalid request", details={"status_code": 400})
        return example()

    monkeypatch.setattr(q, "run_triage_with_details", run)
    rows, errors = asyncio.run(q.collect(REPO, [17, 418], tmp_path / "batch"))
    assert len(rows) == 1 and [e["number"] for e in errors] == [17]


def test_repeated_resume_after_quota_preserves_unchecked_answers(tmp_path, monkeypatch):
    repo = "openminion/openminion"
    numbers = [1268, 1269, 1270]
    source = tmp_path / "source"
    source.mkdir()
    cases = {
        x["issue"]["issue_number"]: x
        for x in q.demo()
        if x["issue"]["issue_number"] in numbers
    }
    for n, record in cases.items():
        (source / f"issue-{n}.json").write_text(json.dumps(record))
    reads = []
    turns = []

    def lookup(repo, n):
        reads.append(n)
        if reads == [1268, 1269]:
            request = httpx.Request(
                "GET", "https://api.github.com/repos/openminion/openminion/issues/1269"
            )
            httpx.Response(429, request=request).raise_for_status()
        return cases[n]["issue"]

    async def model(repo, n):
        turns.append(n)
        return cases[n]

    monkeypatch.setattr(q, "fetch_github_issue", lookup)
    monkeypatch.setattr(q, "fetch_timeline", lambda repo, n: cases[n]["timeline"])
    monkeypatch.setattr(q, "run_triage_with_details", model)
    partial = tmp_path / "partial"
    rows, errors = asyncio.run(q.collect(repo, numbers, partial, True, source))
    assert reads == numbers[:2] and len(rows) == 1
    assert [e["error"] for e in errors] == ["HTTPStatusError", "Deferred"]
    with pytest.raises(ValueError):
        q.load_records(partial)
    final = tmp_path / "final"
    rows, errors = asyncio.run(q.collect(repo, numbers, final, True, partial))
    assert turns == []
    assert not errors and reads == numbers[:2] + numbers
    assert rows == [cases[n] for n in numbers]
    for n in numbers[1:]:
        saved = json.loads((partial / f"issue-{n}.pending").read_text())
        assert "timeline" not in saved
        assert json.loads((source / f"issue-{n}.json").read_text()) == cases[n]
