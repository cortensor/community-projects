"""Pure shadow-state reconciliation of extracted changesets. Zero OpenMinion imports."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from promise_ledger.grounding import check_op_grounding_with_span, normalize_for_grounding
from promise_ledger.models import (
    Changeset,
    Commitment,
    Note,
    PlannedOp,
    ReconcilePlan,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[a-z0-9]+)*")
_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "all",
        "also",
        "and",
        "are",
        "been",
        "before",
        "but",
        "can",
        "for",
        "from",
        "had",
        "has",
        "have",
        "into",
        "its",
        "more",
        "next",
        "not",
        "our",
        "out",
        "over",
        "per",
        "still",
        "team",
        "that",
        "the",
        "this",
        "was",
        "week",
        "were",
        "will",
        "with",
    }
)


def _next_commitment_id(existing_ids: set[str]) -> str:
    idx = 1
    while True:
        candidate = f"c-{idx:02d}"
        if candidate not in existing_ids:
            existing_ids.add(candidate)
            return candidate
        idx += 1


def _subject_matches_quote(subject: str, source_quote: str) -> bool:
    """Verify via token prefix/exact match that the quote fits the ledger subject."""
    norm_subj = normalize_for_grounding(subject)
    tokens = [w for w in _TOKEN_RE.findall(norm_subj) if len(w) >= 3 and w not in _STOPWORDS]
    if len(tokens) < 2:
        return True
    norm_quote = normalize_for_grounding(source_quote)
    quote_tokens = set(_TOKEN_RE.findall(norm_quote))
    matched = sum(
        1
        for tok in tokens
        if (tok in quote_tokens if len(tok) == 3 else tok[:4] in norm_quote)
    )
    return matched >= min(3, (len(tokens) + 1) // 2)


def reconcile_changeset(
    note: Note,
    changeset: Changeset,
    commitments: dict[str, Commitment],
    *,
    base_seq: int = 0,
) -> ReconcilePlan:
    """Deterministically classify proposed ops using a shadow fold of ledger state."""
    shadow: dict[str, Commitment] = {
        cid: comp.model_copy(deep=True) for cid, comp in commitments.items()
    }
    existing_ids = set(shadow.keys())
    open_by_subject: dict[str, str] = {
        normalize_for_grounding(item.subject): cid
        for cid, item in shadow.items()
        if item.status == "open"
    }
    local_aliases: dict[str, str] = {}
    seen_ops: set[tuple[str, str | None, str | None, str]] = set()
    accepted_moves_in_note: dict[str, date] = {}

    planned: list[PlannedOp] = []
    for op in changeset.ops:
        grounded, ground_reason, span = check_op_grounding_with_span(op, note)
        norm_quote = normalize_for_grounding(op.source_quote)
        due_key = op.due.isoformat() if op.due else None

        if not grounded:
            disposition = (
                "needs_human"
                if ground_reason in {"due_unverified", "due_unresolvable"}
                else "reject"
            )
            raw_ref = op.commitment_ref
            resolved = local_aliases.get(raw_ref, raw_ref) if raw_ref else None
            planned.append(
                PlannedOp(
                    op=op,
                    disposition=disposition,
                    reason=ground_reason,
                    resolved_commitment_id=resolved,
                    span=span,
                    prev_due=shadow[resolved].due if resolved and resolved in shadow else None,
                )
            )
            continue

        if op.op == "new":
            norm_subj = normalize_for_grounding(op.subject)
            dup_key = ("new", norm_subj, due_key, norm_quote)
            if dup_key in seen_ops:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="reject",
                        reason="duplicate_op",
                        resolved_commitment_id=open_by_subject.get(norm_subj),
                        span=span,
                    )
                )
                continue
            seen_ops.add(dup_key)

            if op.due is None:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="needs_human",
                        reason="new_without_due",
                        resolved_commitment_id=None,
                        span=span,
                    )
                )
                continue

            if norm_subj in open_by_subject:
                existing_cid = open_by_subject[norm_subj]
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="needs_human",
                        reason="subject_collision",
                        resolved_commitment_id=existing_cid,
                        span=span,
                        prev_due=shadow[existing_cid].due,
                    )
                )
                continue

            # Always allocate server-owned c-NN IDs; treat model ref strictly as local alias
            new_id = _next_commitment_id(existing_ids)
            if op.commitment_ref:
                local_aliases[op.commitment_ref] = new_id
            open_by_subject[norm_subj] = new_id
            shadow[new_id] = Commitment(
                commitment_id=new_id,
                subject=op.subject,
                owner_role=op.owner_role,
                due=op.due,
                status="open",
                due_history=[(op.due, f"shadow:{len(planned)}")],
                last_mentioned=note.note_id,
                restated_dues=[],
                evidence_by_event={},
            )
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="accept",
                    reason="new_commitment",
                    resolved_commitment_id=new_id,
                    span=span,
                    prev_due=None,
                )
            )
            continue

        # move / done / drop / restate require a valid ref (in shadow state or local alias)
        raw_ref = op.commitment_ref
        ref = local_aliases.get(raw_ref, raw_ref) if raw_ref else None
        if not ref or ref not in shadow:
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="reject",
                    reason="unknown_ref",
                    resolved_commitment_id=raw_ref,
                    span=span,
                )
            )
            continue

        target = shadow[ref]
        dup_key = (op.op, ref, due_key, norm_quote)
        if dup_key in seen_ops:
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="reject",
                    reason="duplicate_op",
                    resolved_commitment_id=ref,
                    span=span,
                    prev_due=target.due,
                )
            )
            continue
        seen_ops.add(dup_key)

        if target.status != "open":
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="needs_human",
                    reason="closed_commitment",
                    resolved_commitment_id=ref,
                    span=span,
                    prev_due=target.due,
                )
            )
            continue

        if not _subject_matches_quote(target.subject, op.source_quote):
            planned.append(
                PlannedOp(
                    op=op,
                    disposition="needs_human",
                    reason="ref_subject_mismatch",
                    resolved_commitment_id=ref,
                    span=span,
                    prev_due=target.due,
                )
            )
            continue

        if op.op == "move":
            if op.due is None:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="needs_human",
                        reason="move_missing_due",
                        resolved_commitment_id=ref,
                        span=span,
                        prev_due=target.due,
                    )
                )
                continue
            if op.due == target.due:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="reject",
                        reason="noop_move",
                        resolved_commitment_id=ref,
                        span=span,
                        prev_due=target.due,
                    )
                )
                continue
            if ref in accepted_moves_in_note and accepted_moves_in_note[ref] != op.due:
                planned.append(
                    PlannedOp(
                        op=op,
                        disposition="needs_human",
                        reason="conflicting_ops_in_note",
                        resolved_commitment_id=ref,
                        span=span,
                        prev_due=target.due,
                    )
                )
                continue

        prior_due = target.due
        if op.op == "move" and op.due is not None:
            accepted_moves_in_note[ref] = op.due
            target.due = op.due
            target.due_history.append((op.due, f"shadow:{len(planned)}"))
            target.restated_dues.clear()
        elif op.op == "restate":
            if op.due is not None and target.due is not None and op.due != target.due:
                target.restated_dues.append((op.due, f"shadow:{len(planned)}"))
        elif op.op == "done":
            target.status = "done"
        elif op.op == "drop":
            target.status = "dropped"

        planned.append(
            PlannedOp(
                op=op,
                disposition="accept",
                reason=f"valid_{op.op}",
                resolved_commitment_id=ref,
                span=span,
                prev_due=prior_due,
            )
        )

    canonical = json.dumps(
        {
            "note_id": note.note_id,
            "note_sha256": note.sha256,
            "items": [
                {
                    "op": item.op.model_dump(mode="json"),
                    "disposition": item.disposition,
                    "reason": item.reason,
                    "resolved_commitment_id": item.resolved_commitment_id,
                }
                for item in planned
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    plan_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return ReconcilePlan(
        note_id=note.note_id,
        note_sha256=note.sha256,
        plan_hash=plan_hash,
        base_seq=base_seq,
        items=planned,
    )
