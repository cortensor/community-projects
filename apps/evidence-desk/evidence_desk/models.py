"""Typed contracts for EvidenceDesk.

The verdict model doubles as the OpenMinion ``output_type``: the model must
return JSON that validates against :class:`EvidenceVerdict`, and every quote
it cites is re-checked against the source text at the claimed offsets before
the verdict is trusted.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

VerdictKind = Literal["supported", "unsupported", "duplicate", "stale"]


class Quote(BaseModel):
    """An exact quote from a source document, with character offsets."""

    # Models sometimes omit source_id; the workflow re-derives it by matching
    # text+offsets against the sources, so default to empty rather than fail.
    source_id: str = ""
    text: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @field_validator("end")
    @classmethod
    def _end_after_start(cls, value: int, info) -> int:
        start = info.data.get("start", 0)
        if value < start:
            raise ValueError("quote end offset is before start offset")
        return value

    def verify_against(self, source_text: str) -> bool:
        """True iff the source really contains ``text`` at [start:end]."""
        return source_text[self.start : self.end] == self.text


class FigureCheck(BaseModel):
    claim_figures: list[str] = Field(default_factory=list)
    matched_figures: list[str] = Field(default_factory=list)
    mismatched_figures: list[str] = Field(default_factory=list)
    consistent: bool = True


class Freshness(BaseModel):
    newest_source_date: str | None = None
    age_hours: float | None = None
    window_hours: float = 36.0
    stale: bool = False
    note: str = ""


class DuplicateCheck(BaseModel):
    is_duplicate: bool = False
    similarity: float = Field(default=0.0, ge=0.0, le=1.0)
    matched_claim: str | None = None
    matched_verdict: str | None = None
    risk: Literal["low", "medium", "high"] = "low"


class EvidenceVerdict(BaseModel):
    """Structured verdict returned by the agent (OpenMinion output_type)."""

    verdict: VerdictKind
    # Default: models occasionally omit confidence in otherwise-valid
    # verdict JSON (observed live); that should not discard the verdict.
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    supporting_quotes: list[Quote] = Field(default_factory=list)
    figure_check: FigureCheck = Field(default_factory=FigureCheck)
    freshness: Freshness = Field(default_factory=Freshness)
    duplicate: DuplicateCheck = Field(default_factory=DuplicateCheck)
    reasoning: str = ""


class ReviewerOpinion(BaseModel):
    """Independent second opinion from the reviewer subagent."""

    agree: bool
    reason: str
    issues: list[str] = Field(default_factory=list)
