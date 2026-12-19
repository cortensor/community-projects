"""Tests for OpenMinionClassifier's text-mode retry behaviour.

A fake agent factory stands in for the SDK.  It verifies the parts of
the design that matter: a fresh session per attempt, at most one repair
retry after a parse failure, raw-output callbacks, and a typed
ClassificationError when the model never produces usable JSON.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.classifier import (  # noqa: E402
    ClassificationError,
    OpenMinionClassifier,
)
from triageminion.models import IssueRecord  # noqa: E402

VALID = (
    '{"category": "bug", "severity": "high", '
    '"summary": "Login fails.", "duplicate_of": null, '
    '"duplicate_confidence": 0.0, "reply_draft": "Thanks.", '
    '"rationale": "500 error."}'
)
PROSE = "openminion: The issue involves a password reset returning HTTP 500..."


class FakeResult:
    def __init__(self, text: str) -> None:
        self.text = text
        self.session_id = "fake"


class FakeAgent:
    def __init__(self, harness: "Harness", kwargs: dict) -> None:
        self.harness = harness
        self.kwargs = kwargs

    def __enter__(self) -> "FakeAgent":
        return self

    def __exit__(self, *exc) -> None:
        return None

    def run(self, prompt: str, timeout_seconds: float | None = None) -> FakeResult:
        self.harness.prompts.append(prompt)
        return FakeResult(self.harness.texts.pop(0))


class Harness:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.factory_kwargs: list[dict] = []
        self.prompts: list[str] = []

    def factory(self, **kwargs) -> FakeAgent:
        self.factory_kwargs.append(kwargs)
        return FakeAgent(self, kwargs)


def make_issue() -> IssueRecord:
    return IssueRecord(
        issue_id="ISSUE-001",
        title="Login page returns 500 after password reset",
        body="After resetting a password, the login page returns HTTP 500.",
    )


class OpenMinionClassifierRetryTest(unittest.TestCase):
    def test_valid_json_first_try(self) -> None:
        harness = Harness([VALID])
        classifier = OpenMinionClassifier(agent_factory=harness.factory)
        decision = classifier.classify(make_issue(), [])
        self.assertEqual(decision.category.value, "bug")
        self.assertEqual(len(harness.factory_kwargs), 1)

    def test_prose_then_repair_succeeds_with_fresh_session(self) -> None:
        harness = Harness([PROSE, VALID])
        raw_seen: list[tuple] = []
        classifier = OpenMinionClassifier(
            agent_factory=harness.factory,
            on_raw_output=lambda *args: raw_seen.append(args),
        )
        decision = classifier.classify(make_issue(), [])
        self.assertEqual(decision.severity.value, "high")
        self.assertEqual(len(harness.factory_kwargs), 2)
        sessions = [kw["session_id"] for kw in harness.factory_kwargs]
        self.assertEqual(len(set(sessions)), 2, "each attempt needs a fresh session")
        self.assertIn("could not be used", harness.prompts[1])
        self.assertEqual(len(raw_seen), 2)
        self.assertEqual(raw_seen[0][2], PROSE)

    def test_persistent_garbage_raises_classification_error(self) -> None:
        harness = Harness([PROSE, "still not json"])
        classifier = OpenMinionClassifier(agent_factory=harness.factory)
        with self.assertRaises(ClassificationError) as caught:
            classifier.classify(make_issue(), [])
        self.assertEqual(caught.exception.attempts, 2)
        self.assertEqual(caught.exception.issue_id, "ISSUE-001")


if __name__ == "__main__":
    unittest.main()
