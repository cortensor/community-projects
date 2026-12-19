"""The sender's durable outbox: one row per job, written before anything is sent.

`submit` is a local write that returns at once. The deliverer does the sending, and all
of its state lives here, so a sender that is killed carries on where it stopped.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from outlast.clock import Clock
from outlast.errors import InputConflict, InputTooLarge, UnknownJob
from outlast.hashing import canonical_json, input_sha256
from outlast.sqlite_conns import ThreadConnections
from outlast.store import _check_key

QUEUED = "QUEUED"        # not yet confirmed as accepted by the worker
ACCEPTED = "ACCEPTED"    # the worker holds the job with a matching digest
PARKED = "PARKED"        # the worker is waiting for a person
DEAD = "DEAD"            # the worker needs an operator; may come back if requeued
DONE = "DONE"
REJECTED = "REJECTED"
CANCELLED = "CANCELLED"
CONFLICT = "CONFLICT"    # the worker holds a different job under this key
MISSING = "MISSING"      # the worker no longer knows a job it had accepted

OUTBOX_STATES = (QUEUED, ACCEPTED, PARKED, DEAD, DONE, REJECTED, CANCELLED, CONFLICT, MISSING)
OUTCOMES = frozenset({DONE, REJECTED, CANCELLED})      # final job outcomes: on_final
SETTLED = OUTCOMES | {CONFLICT}                         # never polled again
ATTENTION = frozenset({PARKED, DEAD, CONFLICT, MISSING})  # on_attention

_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    job_key            TEXT PRIMARY KEY,
    method             TEXT NOT NULL,
    input_json         TEXT,
    input_sha256       TEXT NOT NULL,
    state              TEXT NOT NULL,
    worker_state       TEXT,
    cursor             INTEGER,
    step               TEXT,
    progress           REAL,
    result_json        TEXT,
    error_json         TEXT,
    submit_n           INTEGER NOT NULL DEFAULT 1,
    cancel_n           INTEGER NOT NULL DEFAULT 1,
    cancel_requested   INTEGER NOT NULL DEFAULT 0,
    sent               INTEGER NOT NULL DEFAULT 0,
    polls              INTEGER NOT NULL DEFAULT 0,
    failures           INTEGER NOT NULL DEFAULT 0,
    next_at            REAL,
    final_notified     INTEGER NOT NULL DEFAULT 0,
    attention_notified TEXT,
    watch_task         TEXT,
    watch_started      REAL,
    last_error         TEXT,
    created_at         REAL NOT NULL,
    updated_at         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS outbox_due ON outbox (next_at);
CREATE TABLE IF NOT EXISTS outbox_meta (key TEXT PRIMARY KEY, value TEXT);
"""

_COLUMNS = {
    "state", "worker_state", "cursor", "step", "progress", "result_json", "error_json",
    "submit_n", "cancel_n", "cancel_requested", "sent", "polls", "failures", "next_at",
    "final_notified", "attention_notified", "watch_task", "watch_started", "last_error",
    "input_json",
}


@dataclass(frozen=True)
class OutboxRow:
    job_key: str
    method: str
    input: dict | None
    input_sha256: str
    state: str
    worker_state: str | None
    cursor: int | None
    step: str | None
    progress: float | None
    result: Any
    error: dict | None
    submit_n: int
    cancel_n: int
    cancel_requested: bool
    sent: bool
    polls: int
    failures: int
    next_at: float | None
    final_notified: bool
    attention_notified: str | None
    watch_task: str | None
    watch_started: float | None
    last_error: str | None
    created_at: float
    updated_at: float


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


class Outbox:
    def __init__(
        self,
        path: str | Path,
        *,
        sender: str,
        clock: Clock | None = None,
        max_input_bytes: int = 262_144,
    ) -> None:
        if not sender:
            raise ValueError("sender must be a non-empty string")
        self.path = Path(path)
        self.sender = sender
        self.clock = clock or Clock()
        self.max_input_bytes = max_input_bytes
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conns = ThreadConnections(self.path, "outbox")
        self.connection().executescript(_SCHEMA)

    def connection(self) -> sqlite3.Connection:
        return self._conns.get()

    def close(self) -> None:
        self._conns.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self.connection()
        if conn.in_transaction:
            yield conn
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    @staticmethod
    def _row(row: sqlite3.Row | None) -> OutboxRow | None:
        if row is None:
            return None
        return OutboxRow(
            job_key=row["job_key"], method=row["method"], input=_loads(row["input_json"]),
            input_sha256=row["input_sha256"], state=row["state"], worker_state=row["worker_state"],
            cursor=row["cursor"], step=row["step"], progress=row["progress"],
            result=_loads(row["result_json"]), error=_loads(row["error_json"]),
            submit_n=row["submit_n"], cancel_n=row["cancel_n"],
            cancel_requested=bool(row["cancel_requested"]), sent=bool(row["sent"]),
            polls=row["polls"], failures=row["failures"], next_at=row["next_at"],
            final_notified=bool(row["final_notified"]), attention_notified=row["attention_notified"],
            watch_task=row["watch_task"], watch_started=row["watch_started"],
            last_error=row["last_error"], created_at=row["created_at"], updated_at=row["updated_at"],
        )

    # ---- the application's side ----------------------------------------------------------

    def submit(self, job_key: str, method: str, input: dict) -> bool:
        """Queue a job durably and return at once. True if it is new, False if this exact
        job was already submitted. Raises InputConflict if the key holds different input,
        and InputTooLarge for input that could never be sent."""
        _check_key(job_key)
        if not isinstance(method, str) or not method:
            raise ValueError("method must be a non-empty string")
        if not isinstance(input, dict):
            raise ValueError("job input must be a JSON object (a dict)")
        try:
            text = canonical_json(input)
            digest = input_sha256(method, input)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"job input is not valid JSON: {exc}") from exc
        size = len(text.encode("utf-8"))
        if size > self.max_input_bytes:
            raise InputTooLarge(f"input is {size} bytes; the limit is {self.max_input_bytes}")
        now = self.clock.now()
        with self.tx() as conn:
            row = conn.execute(
                "SELECT input_sha256 FROM outbox WHERE job_key = ?", (job_key,)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO outbox (job_key, method, input_json, input_sha256, state, next_at, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (job_key, method, text, digest, QUEUED, now, now, now),
                )
                return True
            if row["input_sha256"] != digest:
                raise InputConflict(f"'{job_key}' was already submitted with different input")
            return False

    def cancel(self, job_key: str) -> None:
        """Ask for a job to be cancelled. One that was never sent is cancelled here and now."""
        with self.tx() as conn:
            row = self._row(
                conn.execute("SELECT * FROM outbox WHERE job_key = ?", (job_key,)).fetchone()
            )
            if row is None:
                raise UnknownJob(job_key)
            if row.state in SETTLED:
                return
            if row.state == QUEUED and not row.sent:
                self._update(conn, job_key, state=CANCELLED, next_at=None, input_json=None)
            else:
                self._update(conn, job_key, cancel_requested=1, next_at=self.clock.now())

    def get(self, job_key: str) -> OutboxRow | None:
        return self._row(
            self.connection().execute("SELECT * FROM outbox WHERE job_key = ?", (job_key,)).fetchone()
        )

    def list(self, states: Iterable[str] | None = None, limit: int = 100) -> list[OutboxRow]:
        conn = self.connection()
        if states is None:
            rows = conn.execute(
                "SELECT * FROM outbox ORDER BY created_at, rowid LIMIT ?", (limit,)
            ).fetchall()
        else:
            wanted = list(states)
            marks = ",".join("?" * len(wanted))
            rows = conn.execute(
                f"SELECT * FROM outbox WHERE state IN ({marks}) ORDER BY created_at, rowid LIMIT ?",
                (*wanted, limit),
            ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def count_by_state(self) -> dict[str, int]:
        rows = self.connection().execute("SELECT state, count(*) FROM outbox GROUP BY state")
        return {r[0]: r[1] for r in rows}

    # ---- the deliverer's side ------------------------------------------------------------

    def _update(self, conn: sqlite3.Connection, job_key: str, **fields: Any) -> bool:
        """Write fields of a row. A write that names a state is refused, whole, for a row
        that is settled: a reply that arrives after a job was cancelled or finished here
        must not bring it back. Returns whether the row was written."""
        unknown = set(fields) - _COLUMNS
        if unknown:
            raise ValueError(f"unknown outbox columns: {sorted(unknown)}")
        fields["updated_at"] = self.clock.now()
        columns = ", ".join(f"{name} = ?" for name in fields)
        guard, settled = "", ()
        if "state" in fields:
            settled = tuple(SETTLED)
            guard = f" AND state NOT IN ({','.join('?' * len(settled))})"
        done = conn.execute(
            f"UPDATE outbox SET {columns} WHERE job_key = ?{guard}", (*fields.values(), job_key, *settled)
        )
        return done.rowcount > 0

    def update(self, job_key: str, **fields: Any) -> bool:
        with self.tx() as conn:
            return self._update(conn, job_key, **fields)

    def take_for_submit(self, job_key: str) -> bool:
        """Mark a row as going out, if it is still waiting to. False means it was cancelled
        (or settled) since the caller last read it, and must not be sent."""
        with self.tx() as conn:
            done = conn.execute(
                "UPDATE outbox SET sent = 1, updated_at = ? WHERE job_key = ? AND state = ?",
                (self.clock.now(), job_key, QUEUED),
            )
            return done.rowcount > 0

    def due(self, limit: int = 50, far_future: float | None = None) -> list[OutboxRow]:
        """Rows to handle now. A time more than `far_future` seconds ahead cannot have been
        set by any backoff: the clock has moved backwards, so the row counts as due."""
        now = self.clock.now()
        horizon = now + far_future if far_future is not None else float("inf")
        rows = self.connection().execute(
            "SELECT * FROM outbox WHERE next_at IS NOT NULL AND (next_at <= ? OR next_at > ?) "
            "ORDER BY next_at, rowid LIMIT ?",
            (now, horizon, limit),
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def watching(self) -> list[OutboxRow]:
        rows = self.connection().execute(
            "SELECT * FROM outbox WHERE watch_task IS NOT NULL ORDER BY rowid"
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def awaiting_final_callback(self) -> list[OutboxRow]:
        marks = ",".join("?" * len(OUTCOMES))
        rows = self.connection().execute(
            f"SELECT * FROM outbox WHERE final_notified = 0 AND state IN ({marks}) "
            "ORDER BY created_at, rowid",
            tuple(OUTCOMES),
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def awaiting_attention_callback(self) -> list[OutboxRow]:
        marks = ",".join("?" * len(ATTENTION))
        rows = self.connection().execute(
            f"SELECT * FROM outbox WHERE state IN ({marks}) AND "
            "(attention_notified IS NULL OR attention_notified != state) ORDER BY created_at, rowid",
            tuple(ATTENTION),
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def meta_get(self, key: str) -> str | None:
        row = self.connection().execute(
            "SELECT value FROM outbox_meta WHERE key = ?", (key,)
        ).fetchone()
        return None if row is None else row["value"]

    def meta_set(self, key: str, value: str | None) -> None:
        with self.tx() as conn:
            if value is None:
                conn.execute("DELETE FROM outbox_meta WHERE key = ?", (key,))
            else:
                conn.execute(
                    "INSERT INTO outbox_meta (key, value) VALUES (?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
