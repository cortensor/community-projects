"""Markdown and deterministic JSON rendering for boards and attribution tables."""

from __future__ import annotations

import json

from promise_ledger.models import AttributionRow, Board


def render_board_json(board: Board) -> str:
    """Serialize a Board to canonical, byte-stable JSON."""
    return json.dumps(
        board.model_dump(mode="json"),
        indent=2,
        sort_keys=True,
    ) + "\n"


def render_board_markdown(board: Board) -> str:
    """Render a Board as concise, readable Markdown with verbatim quotes."""
    lines = [
        f"# Promise Ledger Board (as of {board.as_of.isoformat()})",
        "",
        f"- Notes ingested: {board.note_count}",
        f"- Open commitments: {board.open_count}",
        f"- Flagged items: {len(board.items)}",
        "",
    ]
    if not board.items:
        lines.append("No flagged commitments.")
        return "\n".join(lines) + "\n"

    for item in board.items:
        due_str = item.due.isoformat() if item.due else "unscheduled"
        lines.append(
            f"## [{item.flag}] {item.commitment_id} ({item.owner_role}, due {due_str})"
        )
        lines.append(item.headline)
        for ev in item.evidence:
            lines.append(f'  - {ev.note_id} ({ev.note_sha256[:8]}): "{ev.quote}"')
        lines.append("")
    return "\n".join(lines)


def render_attribution_markdown(rows: list[AttributionRow]) -> str:
    """Render three-layer attribution results as a Markdown table."""
    lines = [
        "# Three-Layer Memory Attribution",
        "",
        (
            "| Commitment | Ledger Due | Store Active Dues | Context Records "
            "| Truncated | Model Due | Verdict |"
        ),
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        ledger_s = row.ledger_due.isoformat() if row.ledger_due else "none"
        store_s = (
            ", ".join(d.isoformat() if d else "none" for d in row.store_active_dues)
            or "empty"
        )
        cnt_s = (
            str(row.turn_memory_record_count)
            if row.turn_memory_record_count is not None
            else "n/a"
        )
        trunc_s = (
            str(row.turn_memory_truncated).lower()
            if row.turn_memory_truncated is not None
            else "n/a"
        )
        model_s = row.model_due.isoformat() if row.model_due else "none"
        lines.append(
            f"| {row.commitment_id} | {ledger_s} | {store_s} | {cnt_s} "
            f"| {trunc_s} | {model_s} | {row.verdict} |"
        )
    return "\n".join(lines) + "\n"
