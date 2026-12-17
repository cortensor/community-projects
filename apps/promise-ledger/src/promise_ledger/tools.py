"""OpenMinion @tool definitions for Promise Ledger.

All tool parameters are plain str/int and return dict (no TYPE_CHECKING-only
annotations, avoiding upstream Python 3.14 PEP 649 issue #1188).
Tools open short-lived SQLite read connections per call so OpenMinion worker
threads remain isolated from caller-thread connections.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import tool

from promise_ledger.models import Note
from promise_ledger.store import LedgerStore

_SAFE_ID_RE = re.compile(r"^c-\d{2,4}$")
_MAX_NUDGE_CHARS = 4000


def sanitize_nudge_text(raw: str) -> str:
    """Strip unsafe control characters (preserving tabs/newlines) and enforce size."""
    cleaned = "".join(
        ch for ch in raw if ch in {"\n", "\t"} or ord(ch) >= 32
    ).strip()
    if not cleaned:
        raise ValueError("Nudge text must not be empty.")
    if len(cleaned) > _MAX_NUDGE_CHARS:
        raise ValueError(f"Nudge text exceeds {_MAX_NUDGE_CHARS} characters.")
    return cleaned


@dataclass
class ToolContext:
    """Bound state exposed to Promise Ledger @tool functions."""

    store: LedgerStore
    notes_by_id: dict[str, Note]
    outbox_dir: Path
    db_path: Path | None = None
    write_receipts: list[dict[str, Any]] = field(default_factory=list)

    def resolved_db_path(self) -> Path:
        return self.db_path or self.store.db_path


def _atomic_write_text(target: Path, content: str) -> int:
    """Write text atomically to target with Windows PermissionError retry + fsync."""
    base = target.parent
    raw_bytes = content.encode("utf-8")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=base,
            prefix=".nudge-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(raw_bytes)
            handle.flush()
            os.fsync(handle.fileno())

        last_exc: PermissionError | None = None
        for attempt in range(3):
            try:
                os.replace(tmp_path, target)
                tmp_path = None
                return len(raw_bytes)
            except PermissionError as exc:
                last_exc = exc
                time.sleep(0.05 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
        return len(raw_bytes)
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def build_read_tools(ctx: ToolContext) -> list[Any]:
    """Create read-only tools for extraction and Q&A agents."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def open_commitments(query: str) -> dict[str, Any]:
        """List currently open commitments matching an optional substring query."""
        q = query.strip().casefold()
        items: list[dict[str, Any]] = []
        with LedgerStore(ctx.resolved_db_path()) as read_store:
            folded = read_store.fold()
        for cid, comp in sorted(folded.items()):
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
    """Create the dangerous write_nudge tool restricted strictly to outbox/."""

    @tool(dangerous=True)
    def write_nudge(commitment_id: str, text: str) -> dict[str, Any]:
        """Write an approved nudge draft file strictly under outbox/."""
        if not _SAFE_ID_RE.match(commitment_id):
            raise ValueError(
                f"Invalid commitment_id for outbox filename: {commitment_id!r}"
            )

        with LedgerStore(ctx.resolved_db_path()) as read_store:
            comp = read_store.fold().get(commitment_id)
        if comp is None or comp.status != "open":
            raise ValueError(
                f"Commitment {commitment_id!r} is not an open commitment in the ledger"
            )

        clean_text = sanitize_nudge_text(text) + "\n"
        base = ctx.outbox_dir.resolve()
        base.mkdir(parents=True, exist_ok=True)
        target = base / f"{commitment_id}.md"
        if target.is_dir():
            raise ValueError("Refusing write_nudge target that is a directory")
        if not target.is_symlink() and target.resolve().parent != base:
            raise ValueError("Path traversal outside outbox directory is forbidden")

        existed = target.exists() or target.is_symlink()
        byte_len = _atomic_write_text(target, clean_text)
        sha256 = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
        receipt = {
            "written": True,
            "commitment_id": commitment_id,
            "path": f"outbox/{commitment_id}.md",
            "bytes": byte_len,
            "sha256": sha256,
            "overwrote": existed,
        }
        ctx.write_receipts.append(receipt)
        return receipt

    return write_nudge
