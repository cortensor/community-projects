"""Pure reconciliation of extracted changesets against folded ledger state."""

from __future__ import annotations

import hashlib
import json

from promise_ledger.grounding import check_op_grounding, normalize_for_grounding
from promise_ledger.models import (
    Changeset,
    Commitment,
    Note,
    PlannedOp,
    ReconcilePlan,
)


def _next_commitment_id(existing_ids: set[str]) -> str:
    idx = 1
    while True:
        candidate = f"c-{idx:02d}"
        if candidate not in existing_ids:
            existing_ids.add(candidate)
            return candidate
        idx += 1


def reconcile_changeset(
    note: Note,
    changeset: Changeset,
    commitments: dict[str, Commitment],
) -> ReconcilePlan:
    """Deterministically classify each proposed op as accept, reject, or needs_human."""
    existing_ids = set(commitments.keys())
    open_by_subject: dict[str, str] = {
        normalize_for_grounding(item.subject): cid
        for cid, item in commitments.items()
        if item.status == "open"
    }

    planned: list[PlannedOp] = []
    for op in changeset.ops:
        grounded, ground_reason = check_op_grounding(op, note)
        if not grounded:
            disposition = "needs_human" if ground_reason == "due_unverified" else "reject"
            planned.append(
                PlannedOp(
                    op=op,
                    disposition=disposition,
                    reason=ground_reason,
                    resolved_commitment_id=op.commitment_ref,
                )
            )
            continue

        if op.op == "new":
            norm_subj = normalize_for_grounding(op.subject)
            if norm_subj in open_by_subject:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="needs_human",
                        reason="subject_collision",
                        resolved_commitment_id=open_by_subject[norm_subj],
                    )
                )
                continue
            new_id = (
                op.commitment_ref
                if op.commitment_ref and op.commitment_ref not in existing_ids
                else _next_commitment_id(existing_ids)
            )
            existing_ids.add(new_id)
            open_by_subject[norm_subj] = new_id
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="accept",
                    reason="new_commitment",
                    resolved_commitment_id=new_id,
                )
            )
            continue

        # move / done / drop / restate require a valid commitment_ref
        ref = op.commitment_ref
        if not ref or ref not in commitments:
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="reject",
                    reason="unknown_ref",
                    resolved_commitment_id=ref,
                )
            )
            continue

        if op.op == "move" and op.due is None:
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="needs_human",
                    reason="move_missing_due",
                    resolved_commitment_id=ref,
                )
            )
            continue

        planned.append(
            PlannedOp(
                op=op,
                disposition="accept",
                reason=f"valid_{op.op}",
                resolved_commitment_id=ref,
            )
        )

    canonical = json.dumps(
        {
            "note_id": note.note_id,
            "note_sha256": note.sha256,
            "items": [item.model_dump(mode="json") for item in planned],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    plan_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return ReconcilePlan(
        note_id=note.note_id,
        note_sha256=note.sha256,
        plan_hash=plan_hash,
        items=planned,
    )
