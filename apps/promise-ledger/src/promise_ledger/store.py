"""Event-sourced SQLite ledger store with OCC, gate logging, and hash chain."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from promise_ledger.models import Commitment, LedgerEvent, Note, ReconcilePlan


class NoteRevisionConflict(ValueError):
    """Raised when ingesting a different revision for an already-ingested note_id."""


class BackdatedNote(ValueError):
    """Raised when attempting to ingest a note older than the latest ledger meeting_date."""


class StaleLedger(ValueError):
    """Raised when base_seq does not match ledger head_seq inside BEGIN IMMEDIATE."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS ingested_notes (
    note_id TEXT NOT NULL,
    note_sha256 TEXT PRIMARY KEY,
    meeting_date TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    body TEXT,
    source_path TEXT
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
    approved_at TEXT NOT NULL,
    chain_hash TEXT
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

CREATE TABLE IF NOT EXISTS gate_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id TEXT NOT NULL,
    note_sha256 TEXT NOT NULL,
    idx INTEGER NOT NULL,
    op_json TEXT NOT NULL,
    disposition TEXT NOT NULL,
    reason TEXT NOT NULL,
    resolved_id TEXT,
    created_at TEXT NOT NULL
);
"""


def _event_chain_payload(ev: LedgerEvent) -> str:
    return json.dumps(
        {
            "event_id": ev.event_id,
            "run_id": ev.run_id,
            "note_id": ev.note_id,
            "note_sha256": ev.note_sha256,
            "op": ev.op,
            "commitment_id": ev.commitment_id,
            "subject": ev.subject,
            "owner_role": ev.owner_role,
            "due": ev.due.isoformat() if ev.due else None,
            "prev_due": ev.prev_due.isoformat() if ev.prev_due else None,
            "source_quote": ev.source_quote,
            "provider": ev.provider,
            "model": ev.model,
            "approved_at": ev.approved_at,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _compute_chain_hash(prev_hash: str, ev: LedgerEvent) -> str:
    payload = f"{prev_hash}|{_event_chain_payload(ev)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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
            if ev.due is not None and ev.due != cur.due:
                cur.due = ev.due
                cur.due_history.append((ev.due, ev.event_id))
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
        self._migrate_columns()

    def _migrate_columns(self) -> None:
        note_cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(ingested_notes)").fetchall()
        }
        if "body" not in note_cols:
            self._conn.execute("ALTER TABLE ingested_notes ADD COLUMN body TEXT")
        if "source_path" not in note_cols:
            self._conn.execute("ALTER TABLE ingested_notes ADD COLUMN source_path TEXT")

        ev_cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(ledger_events)").fetchall()
        }
        if "chain_hash" not in ev_cols:
            self._conn.execute("ALTER TABLE ledger_events ADD COLUMN chain_hash TEXT")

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

    def head_seq(self) -> int:
        row = self._conn.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM ledger_events").fetchone()
        return int(row["s"]) if row else 0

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

    def list_ingested_notes(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT note_id, note_sha256, meeting_date, ingested_at, body "
            "FROM ingested_notes ORDER BY meeting_date ASC, note_id ASC"
        ).fetchall()
        return [
            {
                "note_id": str(row["note_id"]),
                "sha256": str(row["note_sha256"]),
                "meeting_date": str(row["meeting_date"]),
                "ingested_at": str(row["ingested_at"]),
                "body": row["body"],
            }
            for row in rows
        ]

    def get_ingested_note(self, note_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT note_id, note_sha256, meeting_date, ingested_at, body "
            "FROM ingested_notes WHERE note_id = ?",
            (note_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "note_id": str(row["note_id"]),
            "sha256": str(row["note_sha256"]),
            "meeting_date": str(row["meeting_date"]),
            "ingested_at": str(row["ingested_at"]),
            "body": row["body"],
        }

    def list_gate_log(self) -> dict[str, list[dict[str, Any]]]:
        rows = self._conn.execute(
            "SELECT note_id, note_sha256, idx, op_json, disposition, reason, "
            "resolved_id, created_at FROM gate_log ORDER BY id ASC"
        ).fetchall()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            nid = str(row["note_id"])
            grouped.setdefault(nid, []).append(
                {
                    "note_id": nid,
                    "note_sha256": str(row["note_sha256"]),
                    "idx": int(row["idx"]),
                    "op": json.loads(row["op_json"]),
                    "disposition": str(row["disposition"]),
                    "reason": str(row["reason"]),
                    "resolved_id": row["resolved_id"],
                    "created_at": str(row["created_at"]),
                }
            )
        return grouped

    def _row_to_event(self, row: sqlite3.Row) -> LedgerEvent:
        return LedgerEvent(
            event_id=row["event_id"],
            run_id=row["run_id"],
            note_id=row["note_id"],
            note_sha256=row["note_sha256"],
            op=row["op"],
            commitment_id=row["commitment_id"],
            subject=row["subject"],
            owner_role=row["owner_role"],
            due=date.fromisoformat(row["due"]) if row["due"] else None,
            prev_due=date.fromisoformat(row["prev_due"]) if row["prev_due"] else None,
            source_quote=row["source_quote"],
            provider=row["provider"],
            model=row["model"],
            approved_at=row["approved_at"],
        )

    def list_events(self) -> list[LedgerEvent]:
        rows = self._conn.execute(
            "SELECT * FROM ledger_events ORDER BY seq ASC"
        ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def verify_chain(self) -> tuple[bool, int | None]:
        """Verify event hash-chain integrity across ledger_events."""
        rows = self._conn.execute(
            "SELECT * FROM ledger_events ORDER BY seq ASC"
        ).fetchall()
        prev_hash = "GENESIS"
        for row in rows:
            recorded = row["chain_hash"]
            if not recorded:
                return False, int(row["seq"])
            ev = self._row_to_event(row)
            expected = _compute_chain_hash(prev_hash, ev)
            if recorded != expected:
                return False, int(row["seq"])
            prev_hash = recorded
        return True, None

    def fold(self) -> dict[str, Commitment]:
        return fold_events(self.list_events())

    def reset(self) -> None:
        """Delete all ledger state inside a single exclusive transaction (Windows-safe)."""
        with self._write_tx() as cur:
            cur.execute("DELETE FROM gate_log")
            cur.execute("DELETE FROM ledger_events")
            cur.execute("DELETE FROM ingested_notes")
            cur.execute("DELETE FROM run_log")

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
        base_seq: int | None = None,
    ) -> list[LedgerEvent]:
        """Atomically persist gate decisions and accepted ops inside BEGIN IMMEDIATE."""
        written: list[LedgerEvent] = []

        with self._write_tx() as cur:
            if cur.execute(
                "SELECT 1 FROM ingested_notes WHERE note_sha256 = ?",
                (note.sha256,),
            ).fetchone():
                return []

            rev_row = cur.execute(
                "SELECT note_sha256 FROM ingested_notes WHERE note_id = ?",
                (note.note_id,),
            ).fetchone()
            if rev_row is not None:
                raise NoteRevisionConflict(
                    f"Note {note.note_id!r} was already ingested with a different revision"
                )

            max_date_row = cur.execute(
                "SELECT MAX(meeting_date) AS m FROM ingested_notes"
            ).fetchone()
            max_date = max_date_row["m"] if max_date_row else None
            if max_date is not None and note.meeting_date.isoformat() < str(max_date):
                raise BackdatedNote(
                    f"Note {note.note_id!r} date {note.meeting_date.isoformat()} "
                    f"predates latest ingested note ({max_date})"
                )

            head_row = cur.execute(
                "SELECT COALESCE(MAX(seq), 0) AS s FROM ledger_events"
            ).fetchone()
            current_seq = int(head_row["s"]) if head_row else 0
            if base_seq is not None and current_seq != base_seq:
                raise StaleLedger(
                    f"Ledger advanced from seq {base_seq} to {current_seq}; retry reconciliation"
                )

            # Read current folded state & tail chain hash inside transaction
            existing_rows = cur.execute(
                "SELECT * FROM ledger_events ORDER BY seq ASC"
            ).fetchall()
            prev_chain = (
                str(existing_rows[-1]["chain_hash"] or "GENESIS")
                if existing_rows
                else "GENESIS"
            )
            current_fold = fold_events([self._row_to_event(r) for r in existing_rows])

            cur.execute(
                """
                INSERT INTO ingested_notes
                (note_id, note_sha256, meeting_date, ingested_at, body, source_path)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    note.note_id,
                    note.sha256,
                    note.meeting_date.isoformat(),
                    approved_at,
                    note.text,
                    note.note_id,
                ),
            )

            for idx, item in enumerate(plan.items):
                cur.execute(
                    """
                    INSERT INTO gate_log (
                        note_id, note_sha256, idx, op_json,
                        disposition, reason, resolved_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        note.note_id,
                        note.sha256,
                        idx,
                        item.op.model_dump_json(),
                        item.disposition,
                        item.reason,
                        item.resolved_commitment_id,
                        approved_at,
                    ),
                )
                if item.disposition != "accept" or not item.resolved_commitment_id:
                    continue
                cid = item.resolved_commitment_id
                prev = current_fold.get(cid)
                fallback_prev = prev.due if prev else None
                prev_due = item.prev_due if item.prev_due is not None else fallback_prev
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
                chain_hash = _compute_chain_hash(prev_chain, ev)
                prev_chain = chain_hash
                cur.execute(
                    """
                    INSERT INTO ledger_events (
                        event_id, run_id, note_id, note_sha256, op, commitment_id,
                        subject, owner_role, due, prev_due, source_quote,
                        provider, model, approved_at, chain_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        chain_hash,
                    ),
                )
                written.append(ev)
                prior_events = [self._row_to_event(r) for r in existing_rows]
                current_fold = fold_events([*prior_events, *written])

        return written
