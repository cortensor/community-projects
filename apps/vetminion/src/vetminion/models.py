"""Structured data model for VetMinion.

The agent's final answer is coerced into :class:`Verdict` by OpenMinion's
``output_type`` machinery, so every field here is part of the contract the
model must satisfy. Deterministic extraction produces :class:`Facts`; the
rubric turns facts into flags and a score the model may explain but not
override.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Facts(BaseModel):
    """Deterministically extracted facts from a listing text."""

    title: str = ""
    sponsor: str = ""
    pool_usd: float | None = None
    winners: int | None = None
    deadline_text: str = ""
    entry_fee_usd: float | None = None
    requires_deposit_or_volume: bool = False
    requires_wallet_pairing: bool = False
    bans_ai_generated: bool = False
    requires_kyc: bool = False
    payout_assets: list[str] = Field(default_factory=list)
    payout_has_staking_lock: bool = False
    mentions_escrow: bool = False
    requires_social_post: bool = False
    requires_public_repo: bool = False
    evidence: dict[str, str] = Field(
        default_factory=dict,
        description="Short verbatim quotes backing each extracted fact.",
    )


class RedFlag(BaseModel):
    code: str
    severity: Literal["hard", "soft"]
    detail: str


class RubricResult(BaseModel):
    score: int = Field(ge=0, le=100)
    suggested_verdict: Literal["gas", "conditional", "skip"]
    flags: list[RedFlag] = Field(default_factory=list)
    positives: list[str] = Field(default_factory=list)


class Verdict(BaseModel):
    """Final structured verdict returned by the agent turn."""

    listing_title: str
    sponsor: str = ""
    verdict: Literal["gas", "conditional", "skip"]
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(min_length=1)
    red_flags: list[str] = Field(default_factory=list)
    payout_asset: str = ""
    payout_window: str = ""
    user_taps: str = "0"
    evidence_quotes: list[str] = Field(default_factory=list)
    next_step: str = ""
