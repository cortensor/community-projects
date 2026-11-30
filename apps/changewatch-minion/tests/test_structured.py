"""Deterministic tests for changewatch.structured (tolerant JSON output)."""

from __future__ import annotations

import pytest

from changewatch.models import FileClusterReview
from changewatch.structured import extract_json_object, run_structured


def test_extract_bare_object():
    assert extract_json_object('{"a": 1}') == {"a": 1}


def test_extract_fenced_object():
    text = "Here is the review:\n```json\n{\"cluster\": \"src\"}\n```\nDone."
    assert extract_json_object(text) == {"cluster": "src"}


def test_extract_prose_embedded_object():
    text = 'openminion: {"cluster": "docs", "summary": "x"} hope this helps'
    assert extract_json_object(text) == {"cluster": "docs", "summary": "x"}


def test_extract_nested_braces():
    text = '{"outer": {"inner": 1}, "list": [1, {"k": 2}]}'
    assert extract_json_object(text) == {
        "outer": {"inner": 1},
        "list": [1, {"k": 2}],
    }


def test_extract_no_object():
    assert extract_json_object("no json here") is None
    assert extract_json_object("") is None


def test_extract_unbalanced_returns_none():
    assert extract_json_object('{"a": 1') is None


class _FakeResult:
    def __init__(self, text):
        self.text = text


class _FakeAgent:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def run(self, prompt, timeout_seconds=None):
        self.calls.append(prompt)
        return _FakeResult(self.replies.pop(0))


class _Log:
    def __init__(self):
        self.errors = []

    def log(self, message):
        pass

    def error(self, stage, exc):
        self.errors.append((stage, exc))


def test_run_structured_accepts_first_try():
    agent = _FakeAgent(
        ['{"cluster": "src", "summary": "s", "risk_level": "low"}']
    )
    out = run_structured(
        agent,
        "prompt",
        FileClusterReview,
        example_json="{}",
        label="review[src]",
        log=_Log(),
    )
    assert out.cluster == "src"
    assert out.risk_level == "low"


def test_run_structured_retries_with_short_prompt_then_accepts():
    agent = _FakeAgent(
        ["not json at all", '{"cluster": "src", "summary": "s", "risk_level": "high"}']
    )
    log = _Log()
    out = run_structured(
        agent,
        "FULL PROMPT WITH DIFF",
        FileClusterReview,
        example_json='{"cluster": "src"}',
        label="review[src]",
        log=log,
        attempts=2,
    )
    assert out.risk_level == "high"
    # Retry prompt is short: it must not resend the full diff.
    assert "FULL PROMPT WITH DIFF" not in agent.calls[1]
    assert len(log.errors) == 1


def test_run_structured_raises_after_exhausted_attempts():
    agent = _FakeAgent(["nope", "still nope"])
    with pytest.raises(ValueError, match="no JSON object"):
        run_structured(
            agent,
            "prompt",
            FileClusterReview,
            example_json="{}",
            label="review[src]",
            log=_Log(),
            attempts=2,
        )
