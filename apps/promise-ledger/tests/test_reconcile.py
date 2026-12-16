"""Tests for pure reconciliation logic."""

from __future__ import annotations

from datetime import date

from promise_ledger.models import Changeset, Commitment, CommitmentOp, Note
from promise_ledger.reconcile import reconcile_changeset


def _note() -> Note:
    return Note(
        note_id="2026-W49",
        meeting_date=date(2026, 12, 1),
        sha256="b" * 64,
        text=(
            "release-lead will freeze v2.4 API schema by 2026-12-11.\n"
            "backend-lead moved missing task to 2026-12-15."
        ),
    )


def test_subject_collision_becomes_needs_human() -> None:
    existing = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="Freeze v2.4 API schema",
            owner_role="release-lead",
            due=date(2026, 12, 4),
            last_mentioned="2026-W48",
        )
    }
    cs = Changeset(
        note_id="2026-W49",
        ops=[
            CommitmentOp(
                op="new",
                subject="freeze v2.4 API schema",
                owner_role="release-lead",
                due=date(2026, 12, 11),
                source_quote="release-lead will freeze v2.4 API schema by 2026-12-11.",
            )
        ],
    )
    plan = reconcile_changeset(_note(), cs, existing)
    assert plan.items[0].disposition == "needs_human"
    assert plan.items[0].reason == "subject_collision"
    assert plan.items[0].resolved_commitment_id == "c-01"


def test_unknown_ref_is_rejected() -> None:
    cs = Changeset(
        note_id="2026-W49",
        ops=[
            CommitmentOp(
                op="move",
                commitment_ref="c-99",
                subject="Missing task",
                owner_role="backend-lead",
                due=date(2026, 12, 15),
                source_quote="backend-lead moved missing task to 2026-12-15.",
            )
        ],
    )
    plan = reconcile_changeset(_note(), cs, {})
    assert plan.items[0].disposition == "reject"
    assert plan.items[0].reason == "unknown_ref"
