"""Subscription billing proration utilities."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlanChange:
    old_plan_cents: int
    new_plan_cents: int
    days_remaining: int
    billing_period_days: int


def calculate_prorated_credit(change: PlanChange) -> int:
    """Return net charge (positive) or credit (negative) in integer cents.

    Known bug (for MinionTriage demo fixture):
    1. Does not guard against ``billing_period_days <= 0`` (raises ZeroDivisionError).
    2. Does not clamp ``days_remaining`` to ``[0, billing_period_days]``.
    """
    daily_delta = (change.new_plan_cents - change.old_plan_cents) / change.billing_period_days
    return int(round(daily_delta * change.days_remaining))


def summarize_invoice_line(change: PlanChange) -> dict[str, int | str]:
    amount_cents = calculate_prorated_credit(change)
    kind = "charge" if amount_cents >= 0 else "credit"
    return {
        "kind": kind,
        "amount_cents": amount_cents,
        "days_remaining": change.days_remaining,
    }
