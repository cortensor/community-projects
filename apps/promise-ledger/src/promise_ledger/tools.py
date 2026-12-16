"""OpenMinion @tool definitions for Promise Ledger.

All tool parameters are plain str/int and return dict (no TYPE_CHECKING-only
annotations, avoiding upstream Python 3.14 PEP 649 issue #1188).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openminion import tool

from promise_ledger.models import Note
from promise_ledger.store import LedgerStore

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


@dataclass
class ToolContext:
    """Bound state exposed to Promise Ledger @tool functions."""

    store: LedgerStore
    notes_by_id: dict[str, Note]
    outbox_dir: Path


def build_read_tools(ctx: ToolContext) -> list[Any]:
    """Create read-only tools for extraction and Q&A agents."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def open_commitments(query: str) -> dict[str, Any]:
        """List currently open commitments matching an optional substring query."""
        q = query.strip().casefold()
        items: list[dict[str, Any]] = []
        for cid, comp in sorted(ctx.store.fold().items()):
            if comp.status != "open":
                continue
            if q and q not in comp.subject.casefold() and q not in cid.casefold():
                continue
            items.append(
                {
                    "commitment_id": cid,
                    "subject": comp.subject,
                    "owner_role": comp.owner_role,
                    "due": comp.due.isoformat() if comp.due else None,
                    "last_mentioned": comp.last_mentioned,
                }
            )
        return {"count": len(items), "items": items}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def note_text(note_id: str) -> dict[str, Any]:
        """Return the normalized text and meeting_date of a loaded note."""
        note = ctx.notes_by_id.get(note_id)
        if note is None:
            return {"found": False, "note_id": note_id, "text": ""}
        return {
            "found": True,
            "note_id": note.note_id,
            "meeting_date": note.meeting_date.isoformat(),
            "text": note.text,
        }

    return [open_commitments, note_text]


def build_nudge_tool(ctx: ToolContext) -> Any:
    """Create the dangerous write_nudge tool restricted strictly to outbox_dir."""

    @tool(dangerous=True)
    def write_nudge(commitment_id: str, text: str) -> dict[str, Any]:
        """Write an approved nudge draft file strictly under outbox/."""
        if not _SAFE_ID_RE.match(commitment_id):
            raise ValueError(f"Invalid commitment_id for outbox filename: {commitment_id!r}")

        base = ctx.outbox_dir.resolve()
        base.mkdir(parents=True, exist_ok=True)
        target = (base / f"{commitment_id}.md").resolve()
        if target.parent != base:
            raise ValueError("Path traversal outside outbox directory is forbidden")

        target.write_text(text.strip() + "\n", encoding="utf-8")
        return {"written": True, "commitment_id": commitment_id, "path": str(target)}

    return write_nudge
