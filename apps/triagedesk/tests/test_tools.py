"""Tests for the OpenMinion tool wrappers (no model or network needed).

The @tool decorator keeps the wrapped function directly callable, so these
tests exercise the real tool code paths against a temporary issue store.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from triagedesk import tools

ISSUE = """---
id: T-1
title: Crash on save
author: tester
created: 2026-12-01
---
The app crashes when saving a large file.
"""


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    issues = tmp_path / "issues"
    issues.mkdir()
    (issues / "T-1.md").write_text(ISSUE, encoding="utf-8")
    state = tmp_path / "state"
    monkeypatch.setenv("TRIAGEDESK_ISSUES_DIR", str(issues))
    monkeypatch.setenv("TRIAGEDESK_STATE_DIR", str(state))
    return state


def test_list_issues_shows_untriaged(workspace: Path) -> None:
    out = tools.list_issues()
    assert "1 untriaged issue(s)" in out
    assert "T-1" in out


def test_read_issue_returns_body(workspace: Path) -> None:
    out = tools.read_issue("T-1")
    assert "Crash on save" in out
    assert "crashes when saving" in out


def test_read_issue_unknown_id(workspace: Path) -> None:
    assert "No issue with id" in tools.read_issue("T-99")


def test_record_triage_writes_ledger(workspace: Path) -> None:
    out = tools.record_triage(
        "T-1", "bug", "P0", "crash, save", "Crashes on save.", "Fix the save path."
    )
    assert out.startswith("Recorded T-1 as bug/P0")
    rows = json.loads((workspace / "ledger.json").read_text(encoding="utf-8"))
    assert rows[0]["labels"] == ["crash", "save"]
    assert "No untriaged issues remain" in tools.list_issues()


def test_record_triage_reports_validation_errors(workspace: Path) -> None:
    out = tools.record_triage("T-1", "urgent", "P0", "", "s", "n")
    assert out.startswith("Could not record triage")
