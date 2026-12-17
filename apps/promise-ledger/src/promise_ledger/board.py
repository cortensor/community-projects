"""Pure deterministic board and full-register flagging. Zero OpenMinion imports."""

from __future__ import annotations

from datetime import date

from promise_ledger.models import Board, BoardFlag, BoardItem, Commitment, Evidence

_FLAG_PRIORITY: dict[BoardFlag, int] = {
    "CONFLICT": 0,
    "OVERDUE": 1,
    "MOVED": 2,
    "SILENT": 3,
}

MAX_BOARD_ITEMS = 5


def _evidence_for_event(commitment: Commitment, event_id: str) -> Evidence | None:
    tup = commitment.evidence_by_event.get(event_id)
    if tup is None:
        return None
    note_id, quote, note_sha256 = tup
    return Evidence(note_id=note_id, quote=quote, note_sha256=note_sha256)


def _latest_evidence(commitment: Commitment) -> list[Evidence]:
    if not commitment.evidence_by_event:
        return []
    last_key = list(commitment.evidence_by_event.keys())[-1]
    ev = _evidence_for_event(commitment, last_key)
    return [ev] if ev is not None else []


def flag_all(
    commitments: dict[str, Commitment],
    note_ids: list[str],
    as_of: date,
) -> list[BoardItem]:
    """Compute and sort every flagged open commitment untruncated."""
    recent_notes = set(note_ids[-2:]) if len(note_ids) >= 2 else set(note_ids)
    open_commitments = [c for c in commitments.values() if c.status == "open"]

    items: list[BoardItem] = []
    for c in open_commitments:
        if c.restated_dues:
            ev_list: list[Evidence] = []
            if c.due_history:
                auth_ev = _evidence_for_event(c, c.due_history[-1][1])
                if auth_ev:
                    ev_list.append(auth_ev)
            stale_due, stale_eid = c.restated_dues[-1]
            stale_ev = _evidence_for_event(c, stale_eid)
            if stale_ev:
                ev_list.append(stale_ev)
            if not ev_list:
                ev_list = _latest_evidence(c)
            due_str = c.due.isoformat() if c.due else "none"
            items.append(
                BoardItem(
                    commitment_id=c.commitment_id,
                    flag="CONFLICT",
                    headline=(
                        f"{c.subject}: ledger due {due_str} vs restated "
                        f"{stale_due.isoformat()}"
                    ),
                    owner_role=c.owner_role,
                    due=c.due,
                    evidence=ev_list,
                )
            )
            continue

        if c.due is not None and c.due < as_of:
            ev_list = _latest_evidence(c)
            items.append(
                BoardItem(
                    commitment_id=c.commitment_id,
                    flag="OVERDUE",
                    headline=(
                        f"{c.subject}: due {c.due.isoformat()} "
                        f"({(as_of - c.due).days}d past {as_of.isoformat()})"
                    ),
                    owner_role=c.owner_role,
                    due=c.due,
                    evidence=ev_list,
                )
            )
            continue

        if len(c.due_history) > 1:
            first_due, first_eid = c.due_history[0]
            last_due, last_eid = c.due_history[-1]
            ev_list = []
            for eid in (first_eid, last_eid):
                ev = _evidence_for_event(c, eid)
                if ev and ev not in ev_list:
                    ev_list.append(ev)
            if not ev_list:
                ev_list = _latest_evidence(c)
            items.append(
                BoardItem(
                    commitment_id=c.commitment_id,
                    flag="MOVED",
                    headline=(
                        f"{c.subject}: moved {len(c.due_history) - 1}x "
                        f"({first_due.isoformat()} -> {last_due.isoformat()})"
                    ),
                    owner_role=c.owner_role,
                    due=c.due,
                    evidence=ev_list,
                )
            )
            continue

        if len(note_ids) >= 2 and c.last_mentioned not in recent_notes:
            ev_list = _latest_evidence(c)
            items.append(
                BoardItem(
                    commitment_id=c.commitment_id,
                    flag="SILENT",
                    headline=(
                        f"{c.subject}: not mentioned in last 2 notes "
                        f"(last seen {c.last_mentioned})"
                    ),
                    owner_role=c.owner_role,
                    due=c.due,
                    evidence=ev_list,
                )
            )

    items.sort(
        key=lambda item: (
            _FLAG_PRIORITY[item.flag],
            item.due or date.max,
            item.commitment_id,
        )
    )
    return items


def build_board(
    commitments: dict[str, Commitment],
    note_ids: list[str],
    as_of: date,
) -> Board:
    """Compute the top actionable board items as of an explicit date."""
    open_count = sum(1 for c in commitments.values() if c.status == "open")
    items = flag_all(commitments, note_ids, as_of)
    return Board(
        as_of=as_of,
        note_count=len(note_ids),
        open_count=open_count,
        items=items[:MAX_BOARD_ITEMS],
    )
