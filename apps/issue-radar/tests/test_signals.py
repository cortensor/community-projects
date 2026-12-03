from __future__ import annotations

from pathlib import Path

import pytest

from issue_radar.models import IssueSnapshot
from issue_radar.signals import IssueIndex, heuristic_signals, tokenize


def issue(number: int, title: str, body: str = "", **kwargs) -> IssueSnapshot:
    return IssueSnapshot(
        repo="o/r",
        number=number,
        title=title,
        body=body,
        updated_at="2026-12-01T00:00:00Z",
        created_at="2026-11-01T00:00:00Z",
        **kwargs,
    )


def test_tokenize_drops_stopwords_and_short_tokens() -> None:
    tokens = tokenize("The runtime should not crash when the tool fails")
    assert "the" not in tokens
    assert "runtime" in tokens
    assert "crash" in tokens


def test_similarity_finds_same_root_cause_not_keyword_noise() -> None:
    issues = [
        issue(1, "Agent.run hangs when provider returns 429", "retry loop never exits"),
        issue(2, "Agent run hangs on rate limit 429", "the retry loop loops forever"),
        issue(3, "Add a dark mode to the desktop app", "theme preference"),
    ]
    index = IssueIndex(issues)
    best = index.similar(1, k=2)
    assert best[0].number == 2
    assert best[0].score > 0.2


def test_duplicate_candidates_respect_threshold() -> None:
    issues = [
        issue(1, "subagent crashes with tools list", "TypeError when passing @tool"),
        issue(2, "subagent(tools=[...]) raises TypeError", "@tool functions crash the child"),
        issue(3, "docs typo in README", "missing comma"),
    ]
    index = IssueIndex(issues)
    pairs = index.duplicate_candidates(threshold=0.3)
    assert any(pair.number in (1, 2) for pair in pairs)
    assert all(pair.score >= 0.3 for pair in pairs)


def test_heuristic_signals_detect_reproduction_and_question() -> None:
    repro = issue(
        1,
        "Crash on start",
        "Steps to reproduce:\n1. run\n\nTraceback...\nversion: 0.1.22",
    )
    signals = heuristic_signals(repro)
    assert signals["has_repro"] is True
    assert signals["has_log"] is True
    assert signals["mentions_version"] is True

    question = issue(2, "How do I reset a session?", "I tried deleting the db.")
    assert heuristic_signals(question)["is_question"] is True
