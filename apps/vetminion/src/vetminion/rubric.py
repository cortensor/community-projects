"""Deterministic vetting rubric.

Encodes a zero-budget agent builder's standing rules: free entry only, no
capital/deposit requirements, no third-party agent-wallet pairing (it swaps
the single active wallet session), no AI-generated bans, minimal human taps,
and a preference for stablecoin payouts with many winner slots. The model
explains the outcome; it does not override hard flags.
"""

from __future__ import annotations

from .models import Facts, RedFlag, RubricResult

STABLECOINS = {"USDC", "USDT", "USDG"}


def score_facts(facts: Facts) -> RubricResult:
    score = 50
    flags: list[RedFlag] = []
    positives: list[str] = []
    hard_skip = False

    if facts.entry_fee_usd is not None and facts.entry_fee_usd > 0:
        score -= 40
        flags.append(
            RedFlag(
                code="ENTRY_FEE",
                severity="hard",
                detail=f"Entry fee ${facts.entry_fee_usd:g} — zero-budget rule broken.",
            )
        )
    elif facts.entry_fee_usd == 0.0:
        score += 5
        positives.append("Free entry stated.")

    if facts.requires_deposit_or_volume:
        score -= 50
        hard_skip = True
        flags.append(
            RedFlag(
                code="DEPOSIT_OR_VOLUME",
                severity="hard",
                detail="Requires deposit, wallet funding, or trading volume.",
            )
        )

    if facts.bans_ai_generated:
        score -= 50
        hard_skip = True
        flags.append(
            RedFlag(
                code="AI_BANNED",
                severity="hard",
                detail="AI-generated entries are disqualified — an agent entry cannot comply honestly.",
            )
        )

    if facts.requires_wallet_pairing:
        score -= 30
        flags.append(
            RedFlag(
                code="WALLET_PAIRING",
                severity="soft",
                detail="Third-party agent-wallet pairing swaps the single active wallet session.",
            )
        )

    if facts.requires_kyc:
        score -= 5
        flags.append(
            RedFlag(
                code="KYC",
                severity="soft",
                detail="Identity/eligibility checks may be required before payout.",
            )
        )

    token_payout = [a for a in facts.payout_assets if a.startswith("$")]
    stable_payout = [a for a in facts.payout_assets if a in STABLECOINS]
    if stable_payout:
        score += 10
        positives.append(f"Stablecoin payout ({', '.join(stable_payout)}).")
    if token_payout:
        score -= 5
        flags.append(
            RedFlag(
                code="TOKEN_PAYOUT",
                severity="soft",
                detail=f"Payout in project token ({', '.join(token_payout)}); liquidity/slippage risk.",
            )
        )
    if facts.payout_has_staking_lock:
        score -= 5
        flags.append(
            RedFlag(
                code="STAKING_LOCK",
                severity="soft",
                detail="Part of the prize is locked in staking.",
            )
        )
    if facts.mentions_escrow:
        score += 10
        positives.append("Escrow mentioned for prizes.")
    if facts.pool_usd is not None and facts.pool_usd >= 1000:
        score += 10
        positives.append(f"Pool ${facts.pool_usd:g} is material.")
    if facts.winners is not None and facts.winners >= 10:
        score += 10
        positives.append(f"{facts.winners} winner slots widen the odds.")
    if facts.requires_public_repo:
        score += 5
        positives.append("Public repo + reproducible demo required (transparency).")
    if facts.requires_social_post:
        score -= 5
        flags.append(
            RedFlag(
                code="SOCIAL_POST",
                severity="soft",
                detail="Needs a human-owned social post (one short session).",
            )
        )

    score = max(0, min(100, score))
    if hard_skip or score < 40:
        verdict = "skip"
    elif score >= 60:
        verdict = "gas"
    else:
        verdict = "conditional"
    return RubricResult(
        score=score, suggested_verdict=verdict, flags=flags, positives=positives
    )
