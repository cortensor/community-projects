"""Offline tests: no network, no model, no OpenMinion runtime."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from minion_triage import github, render  # noqa: E402
from minion_triage.cli import _normalize_issue, _parse_report_text  # noqa: E402
from minion_triage.state import TriageState  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "issues.json").read_text())

REPORT = {
    "summary": "Two defects arrived.",
    "top_priority": 1012,
    "issues": [
        {
            "number": 1012,
            "kind": "bug",
            "area": "api",
            "severity": "critical",
            "duplicate_of": None,
            "needs_info": False,
            "suggested_labels": ["bug", "area:api"],
            "one_line": "turn replay",
            "next_action": "reproduce",
        },
        {
            "number": 1011,
            "kind": "feature",
            "area": "plugins",
            "severity": "low",
            "duplicate_of": 1012,
            "needs_info": True,
            "suggested_labels": ["enhancement"],
            "one_line": "plugin root",
            "next_action": "triage label",
        },
    ],
}


def test_compact_issue_truncates_body_and_keeps_metadata():
    issue = github.compact_issue(FIXTURE[0])
    assert issue["number"] == FIXTURE[0]["number"]
    assert len(issue["body"]) <= github.BODY_EXCERPT_CHARS + 4
    assert "pull_request" not in issue


def test_first_seen_issue_list_skips_known_numbers():
    state = TriageState(Path("/nonexistent/seen.json"))
    state.data["issues"] = {"1012": {}}
    assert state.seen_numbers == {1012}


def test_state_round_trip(tmp_path):
    path = tmp_path / "seen.json"
    state = TriageState(path)
    state.record(REPORT, repo="openminion/openminion")
    again = TriageState(path)
    assert again.seen_numbers == {1012, 1011}
    assert again.last_run()["numbers"] == [1012, 1011]
    assert again.data["issues"]["1012"]["times_seen"] == 1
    again.record(REPORT, repo="openminion/openminion")
    assert TriageState(path).data["issues"]["1012"]["times_seen"] == 2


def test_state_survives_a_corrupt_ledger(tmp_path):
    path = tmp_path / "seen.json"
    path.write_text("{not json")
    state = TriageState(path)
    assert state.seen_numbers == set()
    state.record(REPORT, repo="r")
    assert path.read_text().startswith("{")


def test_render_orders_by_severity_and_marks_duplicates():
    markdown = render.render_report(REPORT, repo="openminion/openminion", generated_at="2026-12-06 22:00 KST")
    assert markdown.index("#1012") < markdown.index("#1011")
    assert "Possible duplicate of: #1012" in markdown
    assert "Start here:** #1012" in markdown


def test_parse_accepts_agent_name_prefix_and_surrounding_prose():
    raw = "openminion: here is the report " + json.dumps(REPORT) + "\nThanks!"
    parsed = _parse_report_text(raw)
    assert parsed["top_priority"] == 1012
    assert len(parsed["issues"]) == 2


def test_parse_rejects_text_without_report():
    with pytest.raises(ValueError):
        _parse_report_text("openminion: [act] closure judgment unavailable")


def test_parse_repairs_synonym_vocabulary():
    payload = {
        "summary": "x",
        "top_priority": 7,
        "issues": [
            {
                "number": 7,
                "kind": "documentation",
                "area": "docs",
                "severity": "blocker",
                "needs_info": False,
                "suggested_labels": ["docs", "a", "b", "c"],
                "one_line": "docs are stale",
                "next_action": "update",
            }
        ],
    }
    parsed = _parse_report_text(json.dumps(payload))
    issue = parsed["issues"][0]
    assert issue["kind"] == "docs"
    assert issue["severity"] == "critical"
    assert len(issue["suggested_labels"]) == 3


def test_normalize_fills_missing_fields():
    issue = _normalize_issue({"number": "12", "kind": "Bug", "severity": "major"})
    assert issue["number"] == 12
    assert issue["kind"] == "bug"
    assert issue["severity"] == "high"
    assert issue["duplicate_of"] is None
    assert issue["next_action"]
