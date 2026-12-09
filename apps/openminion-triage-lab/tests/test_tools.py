from __future__ import annotations

import json
from pathlib import Path

from openminion_triage.store import IssueStore
from openminion_triage.tools import build_tools, tool_names, tool_scopes

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"


def build() -> tuple[list, IssueStore]:
    store = IssueStore.from_file(FIXTURES)
    return build_tools(store), store


def test_tools_are_registered_with_read_only_scope() -> None:
    tools, _ = build()
    scopes = tool_scopes(tools)
    assert scopes == {
        "read_issue": "READ_ONLY",
        "list_issues": "READ_ONLY",
        "issue_stats": "READ_ONLY",
    }


def test_tool_names_are_stable() -> None:
    tools, _ = build()
    assert tool_names(tools) == ["read_issue", "list_issues", "issue_stats"]


def test_read_issue_returns_json_for_a_known_issue() -> None:
    tools, _ = build()
    read_issue = tools[0]
    payload = json.loads(read_issue("ISS-101"))
    assert payload["id"] == "ISS-101"
    assert payload["title"].startswith("Crash on startup")


def test_read_issue_reports_an_unknown_issue_without_raising() -> None:
    tools, _ = build()
    read_issue = tools[0]
    payload = json.loads(read_issue("ISS-999"))
    assert "error" in payload


def test_list_issues_respects_the_limit() -> None:
    tools, _ = build()
    list_issues = tools[1]
    payload = json.loads(list_issues(2))
    assert len(payload) == 2
    assert payload[0]["id"] == "ISS-101"


def test_issue_stats_returns_the_histograms() -> None:
    tools, _ = build()
    stats = json.loads(tools[2]())
    assert stats["issues"] == 5
    assert stats["labels"]["bug"] == 2
