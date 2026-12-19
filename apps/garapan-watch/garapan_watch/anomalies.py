"""Deterministic anomaly rules over collected project statuses.

Rules are intentionally boring and explainable: the model narrates, but the
flags themselves come from code a human can audit. Every rule type-checks its
metrics first — a malformed proof file must never crash the brief.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .collectors import ProjectStatus


@dataclass
class Anomaly:
    project: str
    severity: str  # info | warn | critical
    rule: str
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


def _num(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def detect(statuses: list[ProjectStatus],
           previous: list[ProjectStatus] | None = None,
           brief_date: str | None = None) -> list[Anomaly]:
    prev = {s.project: s for s in (previous or [])}
    out: list[Anomaly] = []
    for s in statuses:
        m = s.metrics if isinstance(s.metrics, dict) else {}
        if not s.ok:
            out.append(Anomaly(s.project, "critical", "run_blocked", s.headline))
        # Stale artifact: internal proof date disagrees with the filename,
        # or the status itself is not from the brief date.
        proof_date = m.get("proof_date")
        if isinstance(proof_date, str) and proof_date:
            out.append(Anomaly(s.project, "warn", "stale_data",
                               f"proof file dated {proof_date} internally"))
        elif brief_date and s.date and s.date != brief_date:
            # >1 day old only: a UTC log timestamp can legitimately lag the
            # local brief date by one day in the early morning.
            from datetime import date as _date
            try:
                age = (_date.fromisoformat(brief_date)
                       - _date.fromisoformat(s.date)).days
            except ValueError:
                age = 0
            if age > 1:
                out.append(Anomaly(s.project, "info", "stale_data",
                                   f"latest status is from {s.date}, "
                                   f"{age} days before {brief_date}"))
        # Emission stopped: claimable/pending rewards stuck at zero.
        zero_days = _num(m.get("zero_days"))
        if _num(m.get("claimed")) == 0 and zero_days is not None \
                and zero_days >= 3:
            out.append(Anomaly(s.project, "warn", "emission_stopped",
                               f"0 claimed for {int(zero_days)} straight days"))
        # Faucet failure recorded in metrics.
        if m.get("faucet_ok") is False:
            out.append(Anomaly(s.project, "warn", "faucet_failed",
                               str(m.get("faucet_error", "faucet claim failed"))))
        # Steps the daily run skipped (budget guard, shortfall, ...).
        skipped = _num(m.get("skipped_steps"))
        if skipped:
            out.append(Anomaly(s.project, "info", "step_skipped",
                               f"{int(skipped)} step(s) skipped this run"))
        # Volume target missed.
        vol, tgt = _num(m.get("volume_usdt")), _num(m.get("target_usdt"))
        if vol is not None and tgt and vol < 0.5 * tgt:
            out.append(Anomaly(s.project, "warn", "volume_shortfall",
                               f"volume ${vol:,.0f} is under half the ${tgt:,.0f} target"))
        # Rank dropped vs previous snapshot (higher number = worse).
        p = prev.get(s.project)
        if p:
            pm = p.metrics if isinstance(p.metrics, dict) else {}
            rank = _num(m.get("rank")) or _num(m.get("rank_after"))
            prank = _num(pm.get("rank")) or _num(pm.get("rank_after"))
            if rank is not None and prank is not None and rank > prank + 25:
                out.append(Anomaly(s.project, "info", "rank_dropped",
                                   f"rank {int(prank)} -> {int(rank)}"))
            eq, peq = _num(m.get("equity")), _num(pm.get("equity"))
            if eq is not None and peq is not None and eq < peq - 500:
                out.append(Anomaly(s.project, "warn", "equity_drop",
                                   f"equity ${peq:,.0f} -> ${eq:,.0f}"))
    # Critical first, then warn, then info — stable within a severity.
    order = {"critical": 0, "warn": 1, "info": 2}
    out.sort(key=lambda a: order.get(a.severity, 3))
    return out
