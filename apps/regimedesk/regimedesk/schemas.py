"""Typed outputs for the RegimeDesk agent (Pydantic).

``RegimeBriefing`` is the main agent's ``output_type``; ``SkepticNote`` is
the delegated skeptic subagent's ``output_type``. OpenMinion validates
model output against these schemas and raises
``AgentOutputValidationError`` (preserving the raw text) on mismatch.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SkepticNote(BaseModel):
    """The skeptic subagent's challenge to a draft regime call."""

    counter_case: str = Field(
        description="The strongest argument that the regime call is wrong, "
        "grounded only in the evidence provided."
    )
    weakest_signal: str = Field(
        description="Which of the four signals is least trustworthy right now, and why."
    )
    flip_trigger: str = Field(
        description="One concrete, observable condition that would flip the call."
    )
    skeptic_confidence: Literal["low", "medium", "high"] = Field(
        description="How strong the counter-case is."
    )


class RegimeBriefing(BaseModel):
    """The final daily market-regime briefing."""

    regime: Literal["Risk-On", "Neutral", "Risk-Off"]
    confidence: Literal["high", "medium", "low"]
    headline: str = Field(description="One-sentence verdict with the key numbers.")
    evidence: list[str] = Field(
        description="3-6 evidence lines, each citing a concrete number from the tools."
    )
    signal_votes: list[str] = Field(
        description="One entry per classifier signal, formatted "
        "'signal=value<unit> (vote) — reading', copied from classify_regime output."
    )
    what_changed: str = Field(
        description="How this verdict compares with the previous stored briefing."
    )
    skeptic_summary: str = Field(
        description="The skeptic's counter-case in one or two sentences, "
        "or 'Skeptic unavailable' if delegation failed."
    )
    desk_response: str = Field(
        description="Why the desk keeps (or softens) the call after the skeptic note."
    )
    watch_items: list[str] = Field(
        description="2-4 concrete things to watch before the next briefing."
    )
    saved: bool = Field(
        description="True only if save_briefing actually persisted this briefing."
    )
    disclaimer: str = Field(
        default="Research aid only — not financial advice. Verify before acting.",
        description="Fixed disclaimer line.",
    )
