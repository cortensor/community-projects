from __future__ import annotations

import json
from pathlib import Path

import pytest

from openminion_triage.store import IssueStore

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"


def test_store_loads_the_fixture_corpus() -> None:
    store = IssueStore.from_file(FIXTURES)
    issues = store.list()
    assert len(issues) == 5
    assert issues[0].id == "ISS-101"


def test_store_returns_none_for_unknown_issue() -> None:
    store = IssueStore.from_file(FIXTURES)
    assert store.get("ISS-999") is None


def test_store_require_raises_for_unknown_issue() -> None:
    store = IssueStore.from_file(FIXTURES)
    with pytest.raises(KeyError):
        store.require("ISS-999")


def test_store_stats_counts_labels_and_languages() -> None:
    store = IssueStore.from_file(FIXTURES)
    stats = store.stats()
    assert stats["issues"] == 5
    labels = stats["labels"]
    assert isinstance(labels, dict)
    assert labels["bug"] == 2
    languages = stats["languages"]
    assert isinstance(languages, dict)
    assert languages["python"] == 2


def test_store_reads_a_bare_list_payload(tmp_path: Path) -> None:
    payload = tmp_path / "issues.json"
    payload.write_text(
        json.dumps(
            [
                {
                    "id": "X-1",
                    "title": "t",
                    "body": "b",
                    "labels": [],
                    "language": "python",
                    "signals": {},
                }
            ]
        ),
        encoding="utf-8",
    )
    store = IssueStore.from_file(payload)
    assert store.list()[0].id == "X-1"


def test_summary_line_mentions_labels_and_language() -> None:
    store = IssueStore.from_file(FIXTURES)
    line = store.require("ISS-101").summary_line()
    assert "ISS-101" in line
    assert "bug" in line
    assert "python" in line
