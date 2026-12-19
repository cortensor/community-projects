"""Deterministic progress-payment (termin) claim evaluation.

The model never decides the money. This module is the source of truth:
given a contract milestone schedule and a contractor claim with evidence,
it computes earned / payable percentages and names missing evidence.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, asdict

@dataclass
class Milestone:
    name: str
    weight_pct: float            # share of total contract value
    evidence_required: list[str]

@dataclass
class Verdict:
    milestone: str
    claimed_pct_of_milestone: float
    earned_pct_of_contract: float
    payable_pct_of_contract: float
    missing_evidence: list[str]
    decision: str                # PAY | PARTIAL | HOLD
    reasons: list[str]

def evaluate_claim(schedule: list[Milestone], milestone_name: str,
                   claimed_pct: float, evidence: list[str]) -> Verdict:
    total = sum(m.weight_pct for m in schedule)
    if abs(total - 100.0) > 0.01:
        raise ValueError(f"schedule weights sum to {total}, expected 100")
    ms = next((m for m in schedule if m.name == milestone_name), None)
    if ms is None:
        raise ValueError(f"unknown milestone: {milestone_name!r}")
    claimed = max(0.0, min(100.0, float(claimed_pct)))
    have = {e.strip().lower() for e in evidence}
    missing = [e for e in ms.evidence_required if e.strip().lower() not in have]
    earned = round(ms.weight_pct * claimed / 100.0, 4)
    reasons = []
    if missing:
        # No evidence, no full pay: hold half until evidence arrives.
        payable = round(earned / 2, 4)
        decision = "PARTIAL" if claimed > 0 else "HOLD"
        reasons.append(f"missing evidence: {', '.join(missing)} -> 50% held")
    else:
        payable = earned
        decision = "PAY" if claimed > 0 else "HOLD"
        reasons.append("all required evidence present")
    if claimed_pct > 100:
        reasons.append(f"claim {claimed_pct}% capped at 100% of milestone")
    return Verdict(ms.name, claimed, earned, payable, missing, decision, reasons)

def evaluate_json(payload: str) -> str:
    """JSON in -> JSON verdict out. This is the exact tool surface the agent calls."""
    d = json.loads(payload)
    schedule = [Milestone(**m) for m in d["schedule"]]
    v = evaluate_claim(schedule, d["milestone"], d["claimed_pct"], d.get("evidence", []))
    return json.dumps(asdict(v), indent=2)
