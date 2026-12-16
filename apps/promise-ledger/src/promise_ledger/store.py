"""Event-sourced SQLite ledger store and deterministic state fold."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from promise_ledger.models import Commitment, LedgerEvent, Note, ReconcilePlan

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ingested_notes (
    note_id TEXT NOT NULL,
    note_sha256 TEXT PRIMARY KEY,
    meeting_date TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    run_id TEXT NOT NULL,
    note_id TEXT NOT NULL,
    note_sha256 TEXT NOT NULL,
    op TEXT NOT NULL,
    commitment_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    owner_role TEXT NOT NULL,
    due TEXT,
    prev_due TEXT,
    source_quote TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    approved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_log (
    run_id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL,
    note_sha256 TEXT NOT NULL,
    preset TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def fold_events(events: list[LedgerEvent]) -> dict[str, Commitment]:
    """Deterministically fold ordered LedgerEvents into current Commitment state."""
    state: dict[str, Commitment] = {}
    for ev in events:
        cid = ev.commitment_id
        if ev.op == "new":
            due_history = [(ev.due, ev.event_id)] if ev.due is not None else []
            state[cid] = Commitment(
                commitment_id=cid,
                subject=ev.subject,
                owner_role=ev.owner_role,
                due=ev.due,
                status="open",
                due_history=due_history,
                last_mentioned=ev.note_id,
                restated_dues=[],
                evidence_by_event={
                    ev.event_id: (ev.note_id, ev.source_quote, ev.note_sha256)
                },
            )
            continue

        cur = state.get(cid)
        if cur is None:
            continue

        cur.evidence_by_event[ev.event_id] = (ev.note_id, ev.source_quote, ev.note_sha256)
        cur.last_mentioned = ev.note_id

        if ev.op == "move":
            if ev.due is not None:
                cur.due = ev.due
                cur.due_history.append((ev.due, ev.event_id))
                # A formal move establishes the new authoritative due date;
                # subsequent stale restatements will populate restated_dues.
                cur.restated_dues.clear()
        elif ev.op == "restate":
            if ev.due is not None and cur.due is not None and ev.due != cur.due:
                cur.restated_dues.append((ev.due, ev.event_id))
        elif ev.op == "done":
            cur.status = "done"
        elif ev.op == "drop":
            cur.status = "dropped"

    return state


class LedgerStore:
    """Single-writer SQLite event store for Promise Ledger."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.db_path),
            isolation_level=None,
            timeout=15.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LedgerStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @contextmanager
    def _write_tx(self) -> Iterator[sqlite3.Cursor]:
        cur = self._conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            yield cur
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()

    def has_note_sha(self, note_sha256: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM ingested_notes WHERE note_sha256 = ?",
            (note_sha256,),
        ).fetchone()
        return row is not None

    def list_ingested_note_ids(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT note_id FROM ingested_notes ORDER BY meeting_date ASC, note_id ASC"
        ).fetchall()
        return [str(row["note_id"]) for row in rows]

    def list_events(self) -> list[LedgerEvent]:
        rows = self._conn.execute(
            "SELECT * FROM ledger_events ORDER BY seq ASC"
        ).fetchall()
        events: list[LedgerEvent] = []
        for row in rows:
            events.append(
                LedgerEvent(
                    event_id=row["event_id"],
                    run_id=row["run_id"],
                    note_id=row["note_id"],
                    note_sha256=row["note_sha256"],
                    op=row["op"],
                    commitment_id=row["commitment_id"],
                    subject=row["subject"],
                    owner_role=row["owner_role"],
                    due=date.fromisoformat(row["due"]) if row["due"] else None,
                    prev_due=(
                        date.fromisoformat(row["prev_due"]) if row["prev_due"] else None
                    ),
                    source_quote=row["source_quote"],
                    provider=row["provider"],
                    model=row["model"],
                    approved_at=row["approved_at"],
                )
            )
        return events

    def fold(self) -> dict[str, Commitment]:
        return fold_events(self.list_events())

    def record_run_status(
        self,
        *,
        run_id: str,
        note_id: str,
        note_sha256: str,
        preset: str,
        status: str,
        detail: str,
        created_at: str,
    ) -> None:
        with self._write_tx() as cur:
            cur.execute(
                """
                INSERT OR REPLACE INTO run_log
                (run_id, note_id, note_sha256, preset, status, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, note_id, note_sha256, preset, status, detail, created_at),
            )

    def apply_plan(
        self,
        *,
        note: Note,
        plan: ReconcilePlan,
        run_id: str,
        provider: str,
        model: str,
        approved_at: str,
    ) -> list[LedgerEvent]:
        """Atomically persist all accepted ops from a ReconcilePlan.

        Idempotent on note_sha256: re-ingesting the exact same note is a no-op.
        """
        if self.has_note_sha(note.sha256):
            return []

        current = self.fold()
        written: list[LedgerEvent] = []

        with self._write_tx() as cur:
            cur.execute(
                """
                INSERT INTO ingested_notes (note_id, note_sha256, meeting_date, ingested_at)
                VALUES (?, ?, ?, ?)
                """,
                (note.note_id, note.sha256, note.meeting_date.isoformat(), approved_at),
            )
            for idx, item in enumerate(plan.items):
                if item.disposition != "accept" or not item.resolved_commitment_id:
                    continue
                cid = item.resolved_commitment_id
                prev = current.get(cid)
                prev_due = prev.due if prev else None
                raw_id = f"{note.sha256}:{plan.plan_hash}:{idx}:{cid}:{item.op.op}"
                event_id = "ev-" + hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]
                ev = LedgerEvent(
                    event_id=event_id,
                    run_id=run_id,
                    note_id=note.note_id,
                    note_sha256=note.sha256,
                    op=item.op.op,
                    commitment_id=cid,
                    subject=item.op.subject,
                    owner_role=item.op.owner_role,
                    due=item.op.due,
                    prev_due=prev_due,
                    source_quote=item.op.source_quote,
                    provider=provider,
                    model=model,
                    approved_at=approved_at,
                )
                cur.execute(
                    """
                    INSERT INTO ledger_events (
                        event_id, run_id, note_id, note_sha256, op, commitment_id,
                        subject, owner_role, due, prev_due, source_quote,
                        provider, model, approved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev.event_id,
                        ev.run_id,
                        ev.note_id,
                        ev.note_sha256,
                        ev.op,
                        ev.commitment_id,
                        ev.subject,
                        ev.owner_role,
                        ev.due.isoformat() if ev.due else None,
                        ev.prev_due.isoformat() if ev.prev_due else None,
                        ev.source_quote,
                        ev.provider,
                        ev.model,
                        ev.approved_at,
                    ),
                )
                written.append(ev)

        return written
