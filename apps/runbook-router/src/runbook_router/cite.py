"""Deterministic citation validation - no model, no network.

Every ``answered`` reply is checked against the exact runbook version it cites:

1. the skill id and version must resolve to a stored version of that runbook;
2. the heading must exist in that version;
3. the quote, after whitespace and case normalisation, must appear inside that
   heading's section;
4. an ``answered`` reply with zero surviving citations is downgraded to
   ``insufficient_runbook`` and the reason is recorded;
5. ``confidence="high"`` without citations is never allowed through.

The validator returns a new :class:`Answer`; it never mutates the model output
it was given, so the raw reply can always be compared with the decision in the
run record.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .catalog import Document
from .schemas import MAX_STEPS, QUOTE_MAX_CHARS, Answer, Citation

Resolver = Callable[[str, str], "Document | None"]


def normalize_text(value: str) -> str:
    """Collapse whitespace, case and inline markdown so quotes survive formatting.

    A model that copies a line out of a runbook tends to drop the backticks and the
    emphasis markers, exactly as a reader would when retyping it. Those characters are
    markup, not words, and the bench scorer already ignored them; the validator now
    applies the same rule so a correct quote is not refused for its formatting alone.
    Everything else - word order, punctuation, every other character - still has to
    match, and the *raw* reply stays in the run record next to the decision.
    """

    text = str(value or "").replace("`", "").replace("**", "").replace("*", "")
    return " ".join(text.split()).casefold()


def _contains(haystack: str, needle: str) -> bool:
    return bool(normalize_text(needle).strip()) and normalize_text(needle) in normalize_text(haystack)


@dataclass
class ValidationResult:
    answer: Answer
    reasons: list[str] = field(default_factory=list)
    downgraded: bool = False
    checked_citations: int = 0
    valid_citations: int = 0

    @property
    def ok(self) -> bool:
        return not self.reasons

    def summary(self) -> str:
        if not self.reasons:
            return f"{self.valid_citations}/{self.checked_citations} citations verified"
        head = "; ".join(self.reasons)
        return f"{self.valid_citations}/{self.checked_citations} citations verified ({head})"


def _resolve_citation(
    citation: Citation, resolver: Resolver
) -> tuple[Document | None, str | None]:
    document = resolver(citation.skill_id, citation.skill_version)
    if document is None:
        return None, f"unknown_version:{citation.skill_id}@{citation.skill_version}"
    return document, None


def check_citation(citation: Citation, document: Document) -> tuple[str | None, Citation]:
    """Return ``(reason, citation)``; reason ``None`` means the citation holds."""

    working = citation
    candidates = [working.quote]
    if len(working.quote) > QUOTE_MAX_CHARS:
        clipped = working.quote[:QUOTE_MAX_CHARS].rstrip()
        candidates = [clipped]
        boundary = clipped.rfind(". ")
        if boundary > 60:
            candidates.append(clipped[: boundary + 1])

    section = document.section(working.heading)
    if section is None:
        return f"unknown_heading:{working.skill_id}:{working.heading!r}", working
    for candidate in candidates:
        if _contains(section.text, candidate):
            return None, working.model_copy(update={"quote": candidate})
    if any(_contains(document.text, candidate) for candidate in candidates):
        return f"quote_not_under_heading:{working.skill_id}:{working.heading!r}", working
    return f"quote_not_in_runbook:{working.skill_id}:{working.heading!r}", working


def validate_answer(
    answer: Answer,
    resolver: Resolver,
    *,
    require_steps: bool = True,
) -> ValidationResult:
    """Validate and, if needed, downgrade one model answer."""

    checked = list(answer.citations)
    kept: list[Citation] = []
    reasons: list[str] = []

    for citation in checked:
        document, reason = _resolve_citation(citation, resolver)
        if document is None:
            reasons.append(reason or "unknown_version")
            continue
        citation_reason, cleaned = check_citation(citation, document)
        if citation_reason:
            reasons.append(citation_reason)
            continue
        if cleaned.quote != citation.quote:
            reasons.append(f"quote_trimmed:{citation.skill_id}")
        kept.append(cleaned)

    status = answer.status
    downgraded = False
    steps = list(answer.steps)
    missing = list(answer.missing)
    confidence = answer.confidence

    if status == "answered":
        if not kept:
            status = "insufficient_runbook"
            downgraded = True
            if not reasons:
                reasons.append("no_citations")
        elif require_steps and not steps:
            reasons.append("no_steps")
            status = "insufficient_runbook"
            downgraded = True
    else:
        # A refusal keeps no citations: they would read as partial claims.
        kept = []
        if not missing and not downgraded:
            missing = ["runbook content for this question"]

    if len(steps) > MAX_STEPS:
        steps = steps[:MAX_STEPS]
        reasons.append("steps_truncated")

    if not kept and confidence == "high":
        confidence = "low"
        reasons.append("high_confidence_without_citation")

    validated = answer.model_copy(
        update={
            "status": status,
            "steps": steps,
            "citations": kept,
            "missing": missing,
            "confidence": confidence,
        }
    )
    return ValidationResult(
        answer=validated,
        reasons=reasons,
        downgraded=downgraded,
        checked_citations=len(checked),
        valid_citations=len(kept),
    )


def document_resolver(documents: dict[tuple[str, str], Document]) -> Resolver:
    """Build a resolver over an explicit ``{(skill_id, version): Document}`` map."""

    def resolve(skill_id: str, version: str) -> Document | None:
        return documents.get((skill_id, version)) or documents.get((skill_id, "*"))

    return resolve
