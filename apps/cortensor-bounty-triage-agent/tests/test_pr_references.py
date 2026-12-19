"""Timeline evidence is checked separately from model output."""

import asyncio
import json

import httpx
import pytest

import pr_references as refs
import triage_queue as q


def cross(repo, number, state="open", merged=False):
    return {
        "event": "cross-referenced",
        "source": {
            "issue": {
                "html_url": f"https://github.com/{repo}/pull/{number}",
                "state": state,
                "pull_request": {
                    "merged_at": "2026-12-10T01:00:00Z" if merged else None
                },
            }
        },
    }


def mock_pages(monkeypatch, pages, always_next=False):
    def get(self, url, params):
        assert url == "https://api.github.com/repos/org/repo/issues/123/timeline"
        assert params["per_page"] == 100
        page = params["page"]
        headers = (
            {"Link": '<https://api.github.com/next>; rel="next"'}
            if always_next or page < len(pages)
            else {}
        )
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json=pages[page - 1],
            headers=headers,
        )

    monkeypatch.setattr(httpx.Client, "get", get)


def test_cross_references_follow_pages_and_exclude_external_mentions(monkeypatch):
    first = cross("Org/Repo", 42)
    external = cross("other/project", 8)
    pages = [
        [first, external, {"event": "commented"}],
        [
            first,
            external,
            cross("org/repo", 33, "closed", True),
            cross("org/repo", 65, "closed"),
            {"event": "cross-referenced", "source": {"issue": {"number": 777}}},
        ],
    ]
    mock_pages(monkeypatch, pages)
    data = refs.fetch_timeline("org/repo", 123)
    assert data["pages"] == 2 and data["external_pr_count"] == 1
    assert data["references"] == [
        {"number": 33, "state": "merged"},
        {"number": 42, "state": "open"},
        {"number": 65, "state": "closed"},
    ]


def test_draft_visible_without_overriding_model(monkeypatch):
    from queue_view import render_queue

    event = cross("org/repo", 42)
    event["source"]["issue"]["draft"] = True
    mock_pages(monkeypatch, [[event]])
    references = refs.fetch_timeline("org/repo", 123)["references"]
    assert references == [{"number": 42, "state": "open", "draft": True}]
    data = case()
    data["timeline"] = {**audit(), "references": references}
    row = q.rank([data])[0]
    assert row["action"] == "Coordinate" and row["verdict"] == "GO"
    assert "PR #42 · open draft" in render_queue([row])


def test_draft_transition_between_pages_needs_recheck(monkeypatch):
    pages = [[cross("org/repo", 42)] for _ in range(2)]
    for page, flag in zip(pages, [True, False]):
        page[0]["source"]["issue"]["draft"] = flag
    mock_pages(monkeypatch, pages)
    with pytest.raises(ValueError, match="changed"):
        refs.fetch_timeline("org/repo", 123)


def test_page_budget_never_reports_empty_success(monkeypatch):
    mock_pages(monkeypatch, [[]] * 5, True)
    with pytest.raises(ValueError, match="Incomplete timeline"):
        refs.fetch_timeline("org/repo", 123)


def test_changes_while_paging(monkeypatch):
    mock_pages(
        monkeypatch, [[cross("org/repo", 42)], [cross("org/repo", 42, "closed")]]
    )
    with pytest.raises(ValueError, match="state changed"):
        refs.fetch_timeline("org/repo", 123)


def case():
    return json.loads((q.ROOT / "queue/issue-1269.json").read_text(encoding="utf8"))


def audit():
    return {
        "issue": 1269,
        "repo": "openminion/openminion",
        "pages": 1,
        "checked_at": "2026-12-17T17:00:00Z",
        "references": [],
        "external_pr_count": 1,
    }


@pytest.mark.parametrize(
    "state,action",
    [
        ("open", "Coordinate"),
        ("merged", "Coordinate"),
        ("closed", "Investigate"),
        (None, "Investigate"),
    ],
)
def test_conservative_action_without_changing_model(state, action):
    data = case()
    data["timeline"] = audit()
    if state:
        data["timeline"]["references"].append({"number": 11, "state": state})
    row = q.rank([data])[0]
    assert row["action"] == action and row["verdict"] == "GO"


@pytest.mark.parametrize(
    "key,value",
    [
        ("issue", 1236),
        ("repo", "other/repo"),
        ("checked_at", "2020-01-01T00:00:00Z"),
        ("references", [{"number": 1, "state": "unknown"}]),
    ],
)
def test_bad_attachment(key, value):
    data = case()
    data["timeline"] = {**audit(), key: value}
    with pytest.raises(ValueError):
        q.rank([data])


def test_batch_saves_audit_and_replays_offline(tmp_path, monkeypatch):
    async def run(*args):
        return case()

    monkeypatch.setattr(q, "run_triage_with_details", run)
    monkeypatch.setattr(q, "fetch_timeline", lambda *args: audit())
    folder = tmp_path / "results"
    records, errors = asyncio.run(
        q.collect("openminion/openminion", [1269], folder, True)
    )
    assert not errors and records[0]["timeline"] == audit()
    monkeypatch.setattr(q, "fetch_timeline", None)
    assert q.rank(q.load_records(folder)) == q.rank(records)


def test_unavailable_timeline_demands_manual_review(tmp_path, monkeypatch):
    async def run(*args):
        return case()

    def unavailable(*args):
        raise TimeoutError()

    monkeypatch.setattr(q, "run_triage_with_details", run)
    monkeypatch.setattr(q, "fetch_timeline", unavailable)
    folder = tmp_path / "results"
    records, errors = asyncio.run(
        q.collect("openminion/openminion", [1269], folder, True)
    )
    assert records == [] and errors[0]["error"] == "TimeoutError"
    assert errors[0]["reason"] == "GitHub timeline unavailable or incomplete"
    assert not (folder / "issue-1269.json").exists()


def test_public_snapshots():
    rows = {row["number"]: row for row in q.rank(q.demo())}
    assert rows[875]["timeline"]["references"] == [{"number": 1241, "state": "merged"}]
    assert rows[875]["action"] == "Verify release"
    assert rows[327]["action"] == "Skip"
    assert rows[1236]["timeline"]["external_pr_count"] == 1
    assert "timeline" not in rows[1236]["history"][0]
