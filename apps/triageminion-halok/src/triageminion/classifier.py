"""Classifier implementations for TriageMinion.

Production path: :class:`OpenMinionClassifier` runs one OpenMinion
``Agent.run`` per issue in a **fresh session**, treats the reply as text,
and validates it locally (see :mod:`triageminion.parse` for why
``output_type`` is deliberately not used — finding K2).

The deterministic classifier is a test double only.  It is labelled as
such everywhere and is never presented as model evidence.
"""

from __future__ import annotations

import json
import time
from typing import Callable, Protocol
from uuid import uuid4

from .models import (
    Category,
    DuplicateCandidate,
    IssueRecord,
    Severity,
    TriageDecision,
)
from .parse import DecisionParseError, parse_decision

# Callback signature: (issue_id, attempt, raw_text, elapsed_seconds)
RawOutputCallback = Callable[[str, int, str, float], None]


class ClassificationError(RuntimeError):
    """A model-backed classification failed after all attempts."""

    def __init__(
        self,
        issue_id: str,
        *,
        attempts: int,
        last_error: str,
        last_raw_text: str = "",
    ) -> None:
        super().__init__(
            f"classification of {issue_id} failed after {attempts} "
            f"attempt(s): {last_error}"
        )
        self.issue_id = issue_id
        self.attempts = attempts
        self.last_error = last_error
        self.last_raw_text = last_raw_text


class Classifier(Protocol):
    def classify(
        self,
        issue: IssueRecord,
        duplicate_candidates: list[DuplicateCandidate],
    ) -> TriageDecision:
        """Classify one issue."""


def _default_agent_factory(**kwargs):  # pragma: no cover - thin SDK shim
    from openminion import Agent

    return Agent(**kwargs)


def _schema_block() -> str:
    categories = " | ".join(f'"{item.value}"' for item in Category)
    severities = " | ".join(f'"{item.value}"' for item in Severity)
    return (
        "{\n"
        f'  "category": {categories},\n'
        f'  "severity": {severities},\n'
        '  "summary": "<one sentence describing the issue>",\n'
        '  "duplicate_of": "<one candidate issue ID from the list below, '
        'or null>",\n'
        '  "duplicate_confidence": <number between 0.0 and 1.0>,\n'
        '  "reply_draft": "<short, courteous maintainer reply draft>",\n'
        '  "rationale": "<one or two sentences explaining the classification>"\n'
        "}"
    )


_INSTRUCTIONS = (
    "You are TriageMinion, an issue triage agent for a software project. "
    "You classify exactly one issue per reply. Respond with exactly one "
    "JSON object matching the requested schema and nothing else: no "
    "prose, no markdown, no code fences."
)


class OpenMinionClassifier:
    """Model-backed classifier using the public OpenMinion SDK API.

    Design constraints (measured in ``logs/phase1-real-model.md``):

    - one ``Agent.run`` per issue, in a fresh session per attempt, so no
      accumulated context inflates the prompt;
    - no ``output_type`` — the reply is text, extracted and validated
      locally by :func:`triageminion.parse.parse_decision`;
    - a parse/validation failure triggers at most one repair retry that
      shows the model its error; SDK-level errors (provider, timeout)
      propagate immediately instead of burning another multi-minute call.
    """

    def __init__(
        self,
        *,
        agent_id: str | None = None,
        config_path: str | None = None,
        timeout_seconds: float = 900,
        max_attempts: int = 2,
        agent_factory: Callable[..., object] | None = None,
        on_raw_output: RawOutputCallback | None = None,
        session_prefix: str = "triageminion",
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.agent_id = agent_id
        self.config_path = config_path
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self._agent_factory = agent_factory or _default_agent_factory
        self.on_raw_output = on_raw_output
        self.session_prefix = session_prefix

    # ---------- prompts ----------

    def _base_prompt(
        self,
        issue: IssueRecord,
        duplicate_candidates: list[DuplicateCandidate],
    ) -> str:
        payload = {
            "issue": issue.model_dump(mode="json"),
            "duplicate_candidates": [
                candidate.model_dump(mode="json")
                for candidate in duplicate_candidates
            ],
        }
        return (
            "Classify this issue report. Reply with exactly one JSON "
            "object with these fields:\n"
            + _schema_block()
            + "\n\nRules: duplicate_of must be one of the candidate issue "
            "IDs listed in the input, or null when none of them is the "
            "same underlying problem. Do not invent issue IDs.\n\nInput:\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
        )

    def _repair_prompt(self, base_prompt: str, raw_text: str, error: str) -> str:
        return (
            base_prompt
            + "\n\nYour previous reply could not be used. Error: "
            + error
            + "\nYour previous reply was:\n"
            + raw_text[:2000]
            + "\n\nReply again with exactly one valid JSON object and "
            "nothing else."
        )

    # ---------- main entry point ----------

    def classify(
        self,
        issue: IssueRecord,
        duplicate_candidates: list[DuplicateCandidate],
    ) -> TriageDecision:
        base_prompt = self._base_prompt(issue, duplicate_candidates)
        prompt = base_prompt
        last_error = ""
        last_raw = ""
        for attempt in range(1, self.max_attempts + 1):
            session_id = (
                f"{self.session_prefix}-{issue.issue_id.lower()}"
                f"-a{attempt}-{uuid4().hex[:8]}"
            )
            started = time.perf_counter()
            with self._agent_factory(
                agent_id=self.agent_id,
                config_path=self.config_path,
                instructions=_INSTRUCTIONS,
                session_id=session_id,
            ) as agent:
                result = agent.run(prompt, timeout_seconds=self.timeout_seconds)
            elapsed = time.perf_counter() - started
            raw = getattr(result, "text", "") or ""
            last_raw = raw
            if self.on_raw_output is not None:
                self.on_raw_output(issue.issue_id, attempt, raw, elapsed)
            try:
                return parse_decision(raw)
            except DecisionParseError as exc:
                last_error = str(exc)
                prompt = self._repair_prompt(base_prompt, raw, last_error)
        raise ClassificationError(
            issue.issue_id,
            attempts=self.max_attempts,
            last_error=last_error,
            last_raw_text=last_raw,
        )


class DeterministicSmokeClassifier:
    """Deterministic test double — not a model and not used as demo evidence."""

    def classify(
        self,
        issue: IssueRecord,
        duplicate_candidates: list[DuplicateCandidate],
    ) -> TriageDecision:
        text = f"{issue.title}\n{issue.body}".lower()

        if any(word in text for word in ("feature request", "add support", "would like")):
            category = Category.FEATURE
        elif any(word in text for word in ("how do", "how can", "question")):
            category = Category.QUESTION
        elif any(word in text for word in ("documentation", "docs", "readme")):
            category = Category.DOCUMENTATION
        elif any(
            word in text
            for word in ("error", "crash", "500", "fails", "broken", "cannot")
        ):
            category = Category.BUG
        else:
            category = Category.OTHER

        if any(word in text for word in ("data loss", "security", "credential")):
            severity = Severity.CRITICAL
        elif any(word in text for word in ("500", "crash", "cannot sign in", "blocked")):
            severity = Severity.HIGH
        elif category in {Category.BUG, Category.FEATURE}:
            severity = Severity.MEDIUM
        else:
            severity = Severity.LOW

        duplicate_of = None
        duplicate_confidence = 0.0
        if duplicate_candidates:
            best = duplicate_candidates[0]
            duplicate_of = best.issue_id
            duplicate_confidence = best.similarity

        return TriageDecision(
            category=category,
            severity=severity,
            summary=f"{category.value.title()} report: {issue.title}",
            duplicate_of=duplicate_of,
            duplicate_confidence=duplicate_confidence,
            reply_draft=(
                f"Thanks for the report. We classified this as a "
                f"{severity.value}-severity {category.value} and will route it "
                "to a maintainer for review."
            ),
            rationale="Deterministic keyword classification for smoke tests only.",
        )
