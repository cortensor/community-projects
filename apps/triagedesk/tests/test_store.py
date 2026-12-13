"""Unit tests for TriageDesk's model-free core (triagedesk.store)."""

from __future__ import annotations

from pathlib import Path

import pytest

from triagedesk.store import Store, parse_issue

ISSUE_A = """---
id: T-1
title: Crash on save
author: tester
created: 2026-12-01
---
The app crashes when saving a large file.
"""

ISSUE_B = """---
id: T-2
title: Add dark mode
author: tester
created: 2026-12-02
---
Please add a dark mode.
"""


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    issues = tmp_path / "issues"
    issues.mkdir()
    (issues / "T-1.md").write_text(ISSUE_A, encoding="utf-8")
    (issues / "T-2.md").write_text(ISSUE_B, encoding="utf-8")
    return Store(issues_dir=issues, state_dir=tmp_path / "state")


def test_parse_issue_reads_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "X.md"
    path.write_text(ISSUE_A, encoding="utf-8")
    issue = parse_issue(path)
    assert issue.issue_id == "T-1"
    assert issue.title == "Crash on save"
    assert "crashes when saving" in issue.body


def test_all_issues_sorted_and_complete(store: Store) -> None:
    assert [i.issue_id for i in store.all_issues()] == ["T-1", "T-2"]


def test_record_triage_roundtrip(store: Store) -> None:
    record = store.record_triage(
        "T-1", "bug", "P0", ["crash", "save"], "Crashes on save.", "Fix save path."
    )
    assert record.category == "bug"
    assert [r.issue_id for r in store.records()] == ["T-1"]
    assert [i.issue_id for i in store.untriaged_issues()] == ["T-2"]


def test_record_triage_rejects_bad_category(store: Store) -> None:
    with pytest.raises(ValueError):
        store.record_triage("T-1", "urgent", "P0", [], "s", "n")


def test_record_triage_rejects_bad_priority(store: Store) -> None:
    with pytest.raises(ValueError):
        store.record_triage("T-1", "bug", "P9", [], "s", "n")


def test_record_triage_rejects_unknown_issue(store: Store) -> None:
    with pytest.raises(ValueError):
        store.record_triage("T-99", "bug", "P0", [], "s", "n")


def test_record_triage_rejects_duplicate(store: Store) -> None:
    store.record_triage("T-1", "bug", "P0", [], "s", "n")
    with pytest.raises(ValueError):
        store.record_triage("T-1", "bug", "P1", [], "s", "n")


def test_digest_orders_by_priority(store: Store) -> None:
    store.record_triage("T-2", "feature", "P2", ["ui"], "Dark mode.", "Scope it.")
    store.record_triage("T-1", "bug", "P0", ["crash"], "Crash.", "Fix it.")
    digest = store.render_digest()
    assert digest.index("T-1") < digest.index("T-2")
    assert "Triaged 2 issue(s)" in digest


def test_digest_empty(store: Store) -> None:
    assert "No issues triaged yet" in store.render_digest()
