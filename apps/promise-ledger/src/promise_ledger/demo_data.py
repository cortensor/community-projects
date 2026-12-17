"""Deterministic recorded Changesets for offline replay of the 4-week corpus."""

from __future__ import annotations

from datetime import date

from promise_ledger.models import Changeset, CommitmentOp


def corpus_changesets() -> dict[str, Changeset]:
    """Return recorded Changesets matching examples/corpus/week-01..04.md."""
    return {
        "2026-W48": Changeset(
            note_id="2026-W48",
            ops=[
                CommitmentOp(
                    op="new",
                    commitment_ref="c-01",
                    subject="Freeze v2.4 API schema",
                    owner_role="release-lead",
                    due=date(2026, 12, 4),
                    source_quote=(
                        "release-lead will freeze v2.4 API schema by 2026-12-04 "
                        "so client teams can cut release candidates."
                    ),
                ),
                CommitmentOp(
                    op="new",
                    commitment_ref="c-02",
                    subject="Provision staging TLS rotation",
                    owner_role="infra-lead",
                    due=date(2026, 12, 22),
                    source_quote=(
                        "infra-lead will provision staging TLS rotation by 2026-12-22 "
                        "before the holiday freeze."
                    ),
                ),
                CommitmentOp(
                    op="new",
                    commitment_ref="c-03",
                    subject="Publish migration checklist",
                    owner_role="docs-lead",
                    due=date(2026, 12, 11),
                    source_quote=(
                        "docs-lead will publish migration checklist by 2026-12-11 "
                        "for external integrators."
                    ),
                ),
                CommitmentOp(
                    op="new",
                    commitment_ref="c-04",
                    subject="Complete load-test baseline",
                    owner_role="qa-lead",
                    due=date(2026, 12, 8),
                    source_quote=(
                        "qa-lead will complete load-test baseline by 2026-12-08 "
                        "on the staging cluster."
                    ),
                ),
            ],
        ),
        "2026-W49": Changeset(
            note_id="2026-W49",
            ops=[
                CommitmentOp(
                    op="move",
                    commitment_ref="c-01",
                    subject="Freeze v2.4 API schema",
                    owner_role="release-lead",
                    due=date(2026, 12, 11),
                    source_quote=(
                        "release-lead moved freeze v2.4 API schema from 2026-12-04 "
                        "to 2026-12-11 after pagination feedback."
                    ),
                ),
                CommitmentOp(
                    op="done",
                    commitment_ref="c-04",
                    subject="Complete load-test baseline",
                    owner_role="qa-lead",
                    due=None,
                    source_quote=(
                        "qa-lead completed load-test baseline on 2026-12-01 "
                        "and archived the latency traces."
                    ),
                ),
                CommitmentOp(
                    op="new",
                    commitment_ref="c-05",
                    subject="Ship webhook retry guard",
                    owner_role="backend-lead",
                    due=date(2026, 12, 18),
                    source_quote=(
                        "backend-lead will ship webhook retry guard by 2026-12-18 "
                        "to prevent duplicate deliveries."
                    ),
                ),
            ],
        ),
        "2026-W50": Changeset(
            note_id="2026-W50",
            ops=[
                CommitmentOp(
                    op="move",
                    commitment_ref="c-01",
                    subject="Freeze v2.4 API schema",
                    owner_role="release-lead",
                    due=date(2026, 12, 18),
                    source_quote=(
                        "release-lead moved freeze v2.4 API schema again to 2026-12-18 "
                        "pending error-code review."
                    ),
                ),
                CommitmentOp(
                    op="restate",
                    commitment_ref="c-03",
                    subject="Publish migration checklist",
                    owner_role="docs-lead",
                    due=date(2026, 12, 11),
                    source_quote=(
                        "docs-lead confirmed publish migration checklist is still "
                        "targeting 2026-12-11."
                    ),
                ),
            ],
        ),
        "2026-W51": Changeset(
            note_id="2026-W51",
            ops=[
                CommitmentOp(
                    op="restate",
                    commitment_ref="c-01",
                    subject="Freeze v2.4 API schema",
                    owner_role="backend-lead",
                    due=date(2026, 12, 11),
                    source_quote=(
                        "backend-lead noted in client prep that freeze v2.4 API schema "
                        "is still due 2026-12-11."
                    ),
                ),
                CommitmentOp(
                    op="move",
                    commitment_ref="c-05",
                    subject="Ship webhook retry guard",
                    owner_role="backend-lead",
                    due=date(2026, 12, 21),
                    source_quote=(
                        "backend-lead moved ship webhook retry guard from 2026-12-18 "
                        "to 2026-12-21 after soak-test retries."
                    ),
                ),
            ],
        ),
    }
