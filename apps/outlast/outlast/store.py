"""The durable job store: one SQLite file that is the single source of truth for every job.

Every change to a job goes through this module, inside one transaction, and is checked
against the table of allowed state moves. Application tables (a ledger, for example) may
live in the same file, which is what lets a side effect and the step that made it commit
together.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from outlast.clock import Clock
from outlast.errors import InvalidTransition, OutlastError, UnknownJob
from outlast.hashing import canonical_json, input_sha256
from outlast.sqlite_conns import ThreadConnections

ACCEPTED = "ACCEPTED"
RUNNING = "RUNNING"
RETRY_WAIT = "RETRY_WAIT"
WAITING_APPROVAL = "WAITING_APPROVAL"
DONE = "DONE"
REJECTED = "REJECTED"
CANCELLED = "CANCELLED"
DEAD = "DEAD"

STATES = (ACCEPTED, RUNNING, RETRY_WAIT, WAITING_APPROVAL, DONE, REJECTED, CANCELLED, DEAD)
FINAL = frozenset({DONE, REJECTED, CANCELLED})

# from-state -> states it may move to. Final states move nowhere; DEAD is a resting state.
_ALLOWED: dict[str | None, frozenset[str]] = {
    None: frozenset({ACCEPTED}),
    ACCEPTED: frozenset({RUNNING, CANCELLED}),
    RETRY_WAIT: frozenset({RUNNING, CANCELLED, DEAD}),
    RUNNING: frozenset({RETRY_WAIT, WAITING_APPROVAL, DONE, REJECTED, CANCELLED, DEAD}),
    WAITING_APPROVAL: frozenset({RUNNING, REJECTED, CANCELLED}),
    DEAD: frozenset({ACCEPTED, CANCELLED}),
    DONE: frozenset(),
    REJECTED: frozenset(),
    CANCELLED: frozenset(),
}

# 1: first layout. 2: an effect's receipt is keyed by (job_key, effect_key), not effect_key alone.
SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_key      TEXT PRIMARY KEY,
    sender       TEXT NOT NULL,
    method       TEXT NOT NULL,
    input_json   TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    state        TEXT NOT NULL,
    cursor       INTEGER NOT NULL DEFAULT 0,
    result_json  TEXT,
    error_json   TEXT,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    next_run_at  REAL,
    lease_owner  TEXT,
    lease_until  REAL,
    version      INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs (state, next_run_at);
CREATE TABLE IF NOT EXISTS steps (
    job_key             TEXT NOT NULL,
    seq                 INTEGER NOT NULL,
    name                TEXT NOT NULL,
    state               TEXT NOT NULL,
    attempts            INTEGER NOT NULL DEFAULT 0,
    validation_failures INTEGER NOT NULL DEFAULT 0,
    other_failures      INTEGER NOT NULL DEFAULT 0,
    output_json         TEXT,
    last_error_json     TEXT,
    progress            REAL,
    started_at          REAL,
    finished_at         REAL,
    session_id          TEXT,
    run_id              TEXT,
    thread_id           TEXT,
    PRIMARY KEY (job_key, seq)
);
CREATE TABLE IF NOT EXISTS effects (
    effect_key   TEXT NOT NULL,
    job_key      TEXT NOT NULL,
    step         TEXT NOT NULL,
    receipt_json TEXT,
    applied_at   REAL NOT NULL,
    PRIMARY KEY (job_key, effect_key)
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    job_key     TEXT NOT NULL,
    digest      TEXT NOT NULL,
    prompt_json TEXT NOT NULL,
    state       TEXT NOT NULL,
    decided_by  TEXT,
    decided_at  REAL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at        REAL NOT NULL,
    kind      TEXT NOT NULL,
    job_key   TEXT,
    step      TEXT,
    attempt   INTEGER,
    data_json TEXT
);
"""


@dataclass(frozen=True)
class Job:
    job_key: str
    sender: str
    method: str
    input: dict
    input_sha256: str
    state: str
    cursor: int
    result: Any
    error: dict | None
    created_at: float
    updated_at: float
    next_run_at: float | None
    lease_owner: str | None
    lease_until: float | None
    version: int

    @property
    def final(self) -> bool:
        return self.state in FINAL


@dataclass(frozen=True)
class Accepted:
    created: bool
    conflict: bool
    job: Job


@dataclass(frozen=True)
class StepRow:
    job_key: str
    seq: int
    name: str
    state: str
    attempts: int
    validation_failures: int
    other_failures: int
    output: Any
    last_error: dict | None
    progress: float | None
    started_at: float | None
    finished_at: float | None
    session_id: str | None
    run_id: str | None
    thread_id: str | None


@dataclass(frozen=True)
class Approval:
    approval_id: str
    job_key: str
    digest: str
    prompt: dict
    state: str
    decided_by: str | None
    decided_at: float | None
    created_at: float


@dataclass(frozen=True)
class Event:
    id: int
    at: float
    kind: str
    job_key: str | None
    step: str | None
    attempt: int | None
    data: dict


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def _check_key(job_key: Any) -> None:
    if not isinstance(job_key, str) or not job_key:
        raise ValueError("job_key must be a non-empty string")
    if len(job_key) > 200:
        raise ValueError("job_key must be at most 200 characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in job_key):
        raise ValueError("job_key must not contain control characters")


def approval_id_for(job_key: str, digest: str) -> str:
    return f"{job_key}#{digest}"


class JobStore:
    def __init__(self, path: str | Path, *, clock: Clock | None = None) -> None:
        self.path = Path(path)
        self.clock = clock or Clock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conns = ThreadConnections(self.path, "job store")
        self._cond = threading.Condition()
        self._prepare_schema(self.connection())

    # ---- connections and transactions ---------------------------------------------------

    def connection(self) -> sqlite3.Connection:
        """This thread's connection. Application tables can share the file through it."""
        return self._conns.get()

    @property
    def closed(self) -> bool:
        return self._conns.closed

    def close(self) -> None:
        """Refuse further use. Safe while other threads are still inside the store: each of
        them finishes the statement or transaction it is in and is refused after that."""
        self._conns.close()
        self._notify()

    def in_tx(self) -> bool:
        return self.connection().in_transaction

    def begin(self) -> sqlite3.Connection:
        """Open a write transaction on this thread (no-op if one is already open)."""
        conn = self.connection()
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        return conn

    def commit(self) -> None:
        conn = self.connection()
        if conn.in_transaction:
            conn.execute("COMMIT")
        self._notify()

    def rollback(self) -> None:
        conn = self.connection()
        if conn.in_transaction:
            conn.execute("ROLLBACK")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A write transaction. Joins the one already open on this thread, if any."""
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
            self._notify()

    def _notify(self) -> None:
        with self._cond:
            self._cond.notify_all()

    # ---- reading -------------------------------------------------------------------------

    @staticmethod
    def _job(row: sqlite3.Row | None) -> Job | None:
        if row is None:
            return None
        return Job(
            job_key=row["job_key"], sender=row["sender"], method=row["method"],
            input=json.loads(row["input_json"]), input_sha256=row["input_sha256"],
            state=row["state"], cursor=row["cursor"], result=_loads(row["result_json"]),
            error=_loads(row["error_json"]), created_at=row["created_at"],
            updated_at=row["updated_at"], next_run_at=row["next_run_at"],
            lease_owner=row["lease_owner"], lease_until=row["lease_until"], version=row["version"],
        )

    @staticmethod
    def _step(row: sqlite3.Row) -> StepRow:
        return StepRow(
            job_key=row["job_key"], seq=row["seq"], name=row["name"], state=row["state"],
            attempts=row["attempts"], validation_failures=row["validation_failures"],
            other_failures=row["other_failures"], output=_loads(row["output_json"]),
            last_error=_loads(row["last_error_json"]), progress=row["progress"],
            started_at=row["started_at"], finished_at=row["finished_at"],
            session_id=row["session_id"], run_id=row["run_id"], thread_id=row["thread_id"],
        )

    def _row(self, conn: sqlite3.Connection, job_key: str) -> sqlite3.Row | None:
        return conn.execute("SELECT * FROM jobs WHERE job_key = ?", (job_key,)).fetchone()

    def get(self, job_key: str) -> Job | None:
        return self._job(self._row(self.connection(), job_key))

    def _must_get(self, conn: sqlite3.Connection, job_key: str) -> sqlite3.Row:
        row = self._row(conn, job_key)
        if row is None:
            raise UnknownJob(job_key)
        return row

    def list_jobs(self, states: Iterable[str] | None = None, limit: int = 100) -> list[Job]:
        conn = self.connection()
        if states is None:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at, rowid LIMIT ?", (limit,)
            ).fetchall()
        else:
            wanted = list(states)
            marks = ",".join("?" * len(wanted))
            rows = conn.execute(
                f"SELECT * FROM jobs WHERE state IN ({marks}) ORDER BY created_at, rowid LIMIT ?",
                (*wanted, limit),
            ).fetchall()
        return [self._job(r) for r in rows]  # type: ignore[misc]

    def count_by_state(self) -> dict[str, int]:
        rows = self.connection().execute("SELECT state, count(*) FROM jobs GROUP BY state")
        return {r[0]: r[1] for r in rows}

    def steps(self, job_key: str) -> list[StepRow]:
        rows = self.connection().execute(
            "SELECT * FROM steps WHERE job_key = ? ORDER BY seq", (job_key,)
        ).fetchall()
        return [self._step(r) for r in rows]

    def step(self, job_key: str, seq: int) -> StepRow | None:
        row = self.connection().execute(
            "SELECT * FROM steps WHERE job_key = ? AND seq = ?", (job_key, seq)
        ).fetchone()
        return None if row is None else self._step(row)

    def outputs(self, job_key: str) -> dict[str, Any]:
        """Committed outputs of finished steps, by step name."""
        rows = self.connection().execute(
            "SELECT name, output_json FROM steps WHERE job_key = ? AND state IN ('DONE','SKIPPED') "
            "ORDER BY seq",
            (job_key,),
        ).fetchall()
        return {r["name"]: _loads(r["output_json"]) for r in rows}

    def events(self, job_key: str | None = None, after_id: int = 0, limit: int = 1000) -> list[Event]:
        conn = self.connection()
        if job_key is None:
            rows = conn.execute(
                "SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (after_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM events WHERE id > ? AND job_key = ? ORDER BY id LIMIT ?",
                (after_id, job_key, limit),
            ).fetchall()
        return [
            Event(r["id"], r["at"], r["kind"], r["job_key"], r["step"], r["attempt"],
                  _loads(r["data_json"]) or {})
            for r in rows
        ]

    def snapshot(self, job_key: str) -> dict | None:
        """The job as it is reported over the wire. Never includes the input."""
        conn = self.connection()
        row = self._row(conn, job_key)
        if row is None:
            return None
        step = conn.execute(
            "SELECT name, attempts, progress FROM steps WHERE job_key = ? AND seq = ?",
            (job_key, row["cursor"]),
        ).fetchone()
        return {
            "state": row["state"],
            "job_key": row["job_key"],
            "input_sha256": row["input_sha256"],
            "sender": row["sender"],
            "method": row["method"],
            "cursor": row["cursor"],
            "step": step["name"] if step else None,
            "attempts": step["attempts"] if step else 0,
            "progress": step["progress"] if step else None,
            "result": _loads(row["result_json"]),
            "error": _loads(row["error_json"]),
            "updated_at": row["updated_at"],
            "version": row["version"],
        }

    def wait_change(self, job_key: str, seen_version: int, timeout_real: float) -> Job | None:
        """Block until the job's version differs from `seen_version`, or the timeout passes.

        Changes made by this process wake the waiter at once; the short poll covers changes
        made by another process.
        """
        deadline = time.monotonic() + timeout_real
        while True:
            job = self.get(job_key)
            if job is None or job.version != seen_version:
                return job
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return job
            with self._cond:
                self._cond.wait(min(remaining, 0.25))

    # ---- events and transitions ----------------------------------------------------------

    def _event(
        self,
        conn: sqlite3.Connection,
        kind: str,
        job_key: str | None,
        *,
        step: str | None = None,
        attempt: int | None = None,
        **data: Any,
    ) -> None:
        clean = {k: v for k, v in data.items() if v is not None}
        conn.execute(
            "INSERT INTO events (at, kind, job_key, step, attempt, data_json) VALUES (?,?,?,?,?,?)",
            (self.clock.now(), kind, job_key, step, attempt, json.dumps(clean) if clean else None),
        )

    def record_event(
        self, kind: str, job_key: str | None, *, step: str | None = None,
        attempt: int | None = None, **data: Any,
    ) -> None:
        """Append to the event log. Callers pass names, counts, timings and ids only."""
        with self.tx() as conn:
            self._event(conn, kind, job_key, step=step, attempt=attempt, **data)

    def _move(self, conn: sqlite3.Connection, row: sqlite3.Row, to: str, **sets: Any) -> None:
        """Change a job's state, checked against the table of allowed moves."""
        if to not in _ALLOWED[row["state"]]:
            raise InvalidTransition(f"{row['job_key']}: {row['state']} -> {to} is not allowed")
        self._touch(conn, row["job_key"], state=to, **sets)

    def _touch(self, conn: sqlite3.Connection, job_key: str, **sets: Any) -> None:
        sets["updated_at"] = self.clock.now()
        columns = ", ".join(f"{name} = ?" for name in sets)
        conn.execute(
            f"UPDATE jobs SET {columns}, version = version + 1 WHERE job_key = ?",
            (*sets.values(), job_key),
        )

    def _prepare_schema(self, conn: sqlite3.Connection) -> None:
        """Create the tables, or bring an older store up to this layout, in one transaction."""
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self._conns.close()
            raise OutlastError(
                f"{self.path} was written by a newer Outlast (layout {version}; this one reads "
                f"up to {SCHEMA_VERSION})"
            )
        if version == SCHEMA_VERSION:
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]  # another process may have got here first
            has_effects = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'effects'"
            ).fetchone()
            old_effects = version == 1 and has_effects is not None
            if old_effects:
                conn.execute("ALTER TABLE effects RENAME TO effects_v1")
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
            if old_effects:
                conn.execute(
                    "INSERT INTO effects (effect_key, job_key, step, receipt_json, applied_at) "
                    "SELECT effect_key, job_key, step, receipt_json, applied_at FROM effects_v1"
                )
                conn.execute("DROP TABLE effects_v1")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    def _owned(self, conn: sqlite3.Connection, job_key: str, owner: str) -> sqlite3.Row | None:
        row = self._row(conn, job_key)
        if row is None or row["state"] != RUNNING or row["lease_owner"] != owner:
            return None
        return row

    # ---- accepting, cancelling, requeueing ----------------------------------------------

    def accept(self, job_key: str, sender: str, method: str, input: dict) -> Accepted:
        """Store a job. The same key with the same input and sender is a no-op; anything
        else under an existing key is a conflict and changes nothing."""
        _check_key(job_key)
        if not isinstance(sender, str) or not sender or not isinstance(method, str) or not method:
            raise ValueError("sender and method must be non-empty strings")
        if not isinstance(input, dict):
            raise ValueError("job input must be a JSON object (a dict)")
        try:
            text = canonical_json(input)
            digest = input_sha256(method, input)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"job input is not valid JSON: {exc}") from exc
        now = self.clock.now()
        with self.tx() as conn:
            row = self._row(conn, job_key)
            if row is None:
                conn.execute(
                    "INSERT INTO jobs (job_key, sender, method, input_json, input_sha256, state, "
                    "created_at, updated_at, next_run_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (job_key, sender, method, text, digest, ACCEPTED, now, now, now),
                )
                self._event(conn, "accepted", job_key)
                created, conflict = True, False
            elif row["input_sha256"] != digest or row["sender"] != sender:
                self._event(
                    conn, "conflict", job_key,
                    same_input=row["input_sha256"] == digest, same_sender=row["sender"] == sender,
                )
                created, conflict = False, True
            else:
                self._event(conn, "duplicate_submit", job_key)
                created, conflict = False, False
            job = self._job(self._row(conn, job_key))
        assert job is not None
        return Accepted(created, conflict, job)

    def cancel(self, job_key: str) -> Job:
        with self.tx() as conn:
            row = self._must_get(conn, job_key)
            if row["state"] not in FINAL:
                self._move(conn, row, CANCELLED, lease_owner=None, lease_until=None, next_run_at=None)
                self._event(conn, "cancelled", job_key, was=row["state"])
            job = self._job(self._row(conn, job_key))
        assert job is not None
        return job

    def requeue(self, job_key: str) -> Job:
        """Put a dead job back in the queue. Finished steps stay finished."""
        with self.tx() as conn:
            row = self._must_get(conn, job_key)
            self._move(conn, row, ACCEPTED, error_json=None, next_run_at=self.clock.now())
            conn.execute(
                "UPDATE steps SET attempts = 0, validation_failures = 0, other_failures = 0, "
                "state = 'PENDING' WHERE job_key = ? AND state NOT IN ('DONE','SKIPPED')",
                (job_key,),
            )
            self._event(conn, "requeued", job_key)
            job = self._job(self._row(conn, job_key))
        assert job is not None
        return job

    def mark_dead(self, job_key: str, error: dict, owner: str | None = None) -> Job:
        """Rest a job as dead. With `owner`, only if the job is still running under that
        claim: a thread that lost the job changes nothing."""
        with self.tx() as conn:
            row = self._must_get(conn, job_key)
            if owner is None or self._owned(conn, job_key, owner) is not None:
                self._move(conn, row, DEAD, error_json=json.dumps(error), lease_owner=None,
                           lease_until=None, next_run_at=None)
                self._event(conn, "dead", job_key, error_type=str(error.get("type", ""))[:120])
            job = self._job(self._row(conn, job_key))
        assert job is not None
        return job

    # ---- approvals -----------------------------------------------------------------------

    def approval_state(self, job_key: str, digest: str) -> str | None:
        row = self.connection().execute(
            "SELECT state FROM approvals WHERE approval_id = ?", (approval_id_for(job_key, digest),)
        ).fetchone()
        return None if row is None else row["state"]

    def pending_approvals(self) -> list[Approval]:
        rows = self.connection().execute(
            "SELECT * FROM approvals WHERE state = 'PENDING' ORDER BY created_at, rowid"
        ).fetchall()
        return [
            Approval(r["approval_id"], r["job_key"], r["digest"], json.loads(r["prompt_json"]),
                     r["state"], r["decided_by"], r["decided_at"], r["created_at"])
            for r in rows
        ]

    def decide(self, approval_id: str, approved: bool, decided_by: str) -> Job:
        """Record a human decision. The first decision stands; later ones change nothing."""
        with self.tx() as conn:
            approval = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if approval is None:
                raise UnknownJob(f"no approval '{approval_id}'")
            job_key = approval["job_key"]
            row = self._must_get(conn, job_key)
            if approval["state"] == "PENDING":
                now = self.clock.now()
                conn.execute(
                    "UPDATE approvals SET state = ?, decided_by = ?, decided_at = ? "
                    "WHERE approval_id = ?",
                    ("APPROVED" if approved else "DENIED", decided_by, now, approval_id),
                )
                if row["state"] == WAITING_APPROVAL:
                    if approved:
                        self._touch(conn, job_key, next_run_at=now)
                        self._event(conn, "approved", job_key)
                    else:
                        error = {"reason": "denied", "by": decided_by}
                        self._move(conn, row, REJECTED, error_json=json.dumps(error), next_run_at=None)
                        self._event(conn, "denied", job_key)
                        self._event(conn, "rejected", job_key, reason="denied")
            job = self._job(self._row(conn, job_key))
        assert job is not None
        return job

    # ---- effects -------------------------------------------------------------------------

    def effect_receipt(self, job_key: str, effect_key: str) -> tuple[bool, Any]:
        """(found, receipt) for an effect of this job. A receipt belongs to the job that
        applied it: two jobs may use the same effect key."""
        row = self.connection().execute(
            "SELECT receipt_json FROM effects WHERE job_key = ? AND effect_key = ?",
            (job_key, effect_key),
        ).fetchone()
        return (False, None) if row is None else (True, _loads(row["receipt_json"]))

    def effect_record(
        self, conn: sqlite3.Connection, effect_key: str, job_key: str, step: str, receipt: Any
    ) -> None:
        conn.execute(
            "INSERT INTO effects (effect_key, job_key, step, receipt_json, applied_at) "
            "VALUES (?,?,?,?,?)",
            (effect_key, job_key, step, canonical_json(receipt), self.clock.now()),
        )
        self._event(conn, "effect_applied", job_key, step=step)

    # ---- used by the worker --------------------------------------------------------------

    def claim_due(
        self, owner: str, limit: int, lease_seconds: float, far_future: float | None = None,
        exclude: Iterable[str] = (),
    ) -> list[str]:
        """Take up to `limit` runnable jobs for `owner`.

        `owner` names one claim. A worker passes "<instance id>:<claim id>", new for every
        call, so a thread still holding an earlier claim of the same job is told apart from
        the one that holds it now. `exclude` lists jobs the caller still has a thread on:
        they wait until that thread has let go.

        A due time more than `far_future` seconds ahead cannot have been set by any backoff:
        the wall clock has moved backwards, so the job is treated as due.
        """
        if limit <= 0:
            return []
        now = self.clock.now()
        horizon = now + far_future if far_future is not None else float("inf")
        busy = list(exclude)
        skip = f"AND job_key NOT IN ({','.join('?' * len(busy))}) " if busy else ""
        with self.tx() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE "
                "((state IN ('ACCEPTED','RETRY_WAIT') AND (next_run_at IS NULL OR next_run_at <= ? "
                "  OR next_run_at > ?)) "
                " OR (state = 'WAITING_APPROVAL' AND next_run_at IS NOT NULL)) "
                f"{skip}"
                "ORDER BY coalesce(next_run_at, 0), created_at, rowid LIMIT ?",
                (now, horizon, *busy, limit),
            ).fetchall()
            for row in rows:
                self._move(conn, row, RUNNING, lease_owner=owner,
                           lease_until=now + lease_seconds, next_run_at=None)
                self._event(conn, "claimed", row["job_key"], was=row["state"])
        return [r["job_key"] for r in rows]

    def heartbeat(self, owner: str, lease_seconds: float) -> None:
        """Note that the worker instance `owner` is alive. Nothing acts on `lease_until`:
        a dead worker's jobs are recovered when the next one starts, not by a timeout. It
        tells an operator when the worker was last seen."""
        with self.tx() as conn:
            conn.execute(
                "UPDATE jobs SET lease_until = ? WHERE state = 'RUNNING' AND "
                "(lease_owner = ? OR substr(lease_owner, 1, ?) = ?)",
                (self.clock.now() + lease_seconds, owner, len(owner) + 1, owner + ":"),
            )

    def void_foreign_leases(self, owner: str) -> list[str]:
        """Requeue every job left RUNNING by a worker instance other than `owner` (claims
        are named "<owner>:<claim id>").

        Called once at start, while holding the store's lock: no other worker is alive, so
        those leases belong to a process that died. The step that was in flight keeps its
        used attempt and is recorded as lost.
        """
        now = self.clock.now()
        with self.tx() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE state = 'RUNNING' AND (lease_owner IS NULL OR "
                "(lease_owner != ? AND substr(lease_owner, 1, ?) != ?)) ORDER BY created_at, rowid",
                (owner, len(owner) + 1, owner + ":"),
            ).fetchall()
            for row in rows:
                conn.execute(
                    "UPDATE steps SET state = 'FAILED', last_error_json = ? "
                    "WHERE job_key = ? AND seq = ? AND state = 'RUNNING'",
                    (json.dumps({"type": "WorkerLost"}), row["job_key"], row["cursor"]),
                )
                self._move(conn, row, RETRY_WAIT, lease_owner=None, lease_until=None, next_run_at=now)
                self._event(conn, "lease_voided", row["job_key"])
        return [r["job_key"] for r in rows]

    def step_begin(self, job_key: str, owner: str, seq: int, name: str) -> StepRow | None:
        """Start an attempt of a step: count it and mark it running. None if the job is no
        longer running under `owner`, or is no longer at this step."""
        now = self.clock.now()
        with self.tx() as conn:
            held = self._owned(conn, job_key, owner)
            if held is None or held["cursor"] != seq:
                return None
            conn.execute(
                "INSERT INTO steps (job_key, seq, name, state, attempts, started_at) "
                "VALUES (?,?,?,'RUNNING',1,?) "
                "ON CONFLICT (job_key, seq) DO UPDATE SET attempts = attempts + 1, "
                "state = 'RUNNING', name = excluded.name, started_at = excluded.started_at, "
                "progress = NULL",
                (job_key, seq, name, now),
            )
            self._touch(conn, job_key)
            row = conn.execute(
                "SELECT * FROM steps WHERE job_key = ? AND seq = ?", (job_key, seq)
            ).fetchone()
            self._event(conn, "step_started", job_key, step=name, attempt=row["attempts"])
        return self._step(row)

    def step_commit(
        self,
        conn: sqlite3.Connection,
        job_key: str,
        owner: str,
        seq: int,
        output: Any,
        *,
        last: bool,
        skipped: bool = False,
    ) -> bool:
        """Record a step's output and advance the job, inside the caller's transaction.

        Returns False, changing nothing, if the job is no longer running under `owner`
        (it was cancelled, for example) or has moved past this step; the caller must then
        roll back.
        """
        row = self._owned(conn, job_key, owner)
        if row is None or row["cursor"] != seq:
            return False
        text = canonical_json(output)
        now = self.clock.now()
        step = conn.execute(
            "SELECT name, attempts FROM steps WHERE job_key = ? AND seq = ?", (job_key, seq)
        ).fetchone()
        name = step["name"] if step else None
        conn.execute(
            "UPDATE steps SET state = ?, output_json = ?, finished_at = ?, progress = 1.0 "
            "WHERE job_key = ? AND seq = ?",
            ("SKIPPED" if skipped else "DONE", text, now, job_key, seq),
        )
        self._event(conn, "step_skipped" if skipped else "step_done", job_key, step=name,
                    attempt=step["attempts"] if step else None)
        if last:
            self._move(conn, row, DONE, cursor=seq + 1, result_json=text, lease_owner=None,
                       lease_until=None, next_run_at=None)
            self._event(conn, "done", job_key)
        else:
            self._touch(conn, job_key, cursor=seq + 1)
        return True

    def step_failed(
        self,
        job_key: str,
        owner: str,
        seq: int,
        *,
        kind: str,
        error: dict,
        to_state: str,
        next_run_at: float | None = None,
    ) -> bool:
        """Record a failed attempt and move the job to RETRY_WAIT, DEAD or REJECTED."""
        if to_state not in (RETRY_WAIT, DEAD, REJECTED):
            raise ValueError(f"a failed step cannot move a job to {to_state}")
        with self.tx() as conn:
            row = self._owned(conn, job_key, owner)
            if row is None:
                return False
            bump = {"validation": "validation_failures", "other": "other_failures"}.get(kind)
            extra = f", {bump} = {bump} + 1" if bump else ""
            conn.execute(
                f"UPDATE steps SET state = 'FAILED', last_error_json = ?{extra} "
                "WHERE job_key = ? AND seq = ?",
                (json.dumps(error), job_key, seq),
            )
            step = conn.execute(
                "SELECT name, attempts FROM steps WHERE job_key = ? AND seq = ?", (job_key, seq)
            ).fetchone()
            name = step["name"] if step else None
            attempt = step["attempts"] if step else None
            error_type = str(error.get("type", ""))[:120] or None
            self._event(conn, "step_failed", job_key, step=name, attempt=attempt, failure=kind,
                        error_type=error_type, to_state=to_state)
            if to_state == RETRY_WAIT:
                self._move(conn, row, RETRY_WAIT, lease_owner=None, lease_until=None,
                           next_run_at=next_run_at if next_run_at is not None else self.clock.now())
            else:
                self._move(conn, row, to_state, error_json=json.dumps(error), lease_owner=None,
                           lease_until=None, next_run_at=None)
                self._event(conn, to_state.lower(), job_key, step=name, error_type=error_type)
        return True

    def step_parked(self, job_key: str, owner: str, seq: int, *, digest: str, prompt: dict) -> bool:
        """Park the job until a person decides. The attempt is given back: waiting for a
        person uses no budget."""
        now = self.clock.now()
        with self.tx() as conn:
            row = self._owned(conn, job_key, owner)
            if row is None:
                return False
            conn.execute(
                "UPDATE steps SET state = 'WAITING', attempts = max(attempts - 1, 0) "
                "WHERE job_key = ? AND seq = ?",
                (job_key, seq),
            )
            approval_id = approval_id_for(job_key, digest)
            conn.execute(
                "INSERT OR IGNORE INTO approvals (approval_id, job_key, digest, prompt_json, state, "
                "created_at) VALUES (?,?,?,?,'PENDING',?)",
                (approval_id, job_key, digest, canonical_json(prompt), now),
            )
            decided = conn.execute(
                "SELECT state FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()["state"]
            self._move(conn, row, WAITING_APPROVAL, lease_owner=None, lease_until=None,
                       next_run_at=None if decided == "PENDING" else now)
            self._event(conn, "parked", job_key)
        return True

    def step_note_failure(self, job_key: str, seq: int, *, kind: str, error: dict) -> None:
        """Record a failed attempt on the step without moving the job (used before a skip)."""
        with self.tx() as conn:
            bump = {"validation": "validation_failures", "other": "other_failures"}.get(kind)
            extra = f", {bump} = {bump} + 1" if bump else ""
            conn.execute(
                f"UPDATE steps SET state = 'FAILED', last_error_json = ?{extra} "
                "WHERE job_key = ? AND seq = ?",
                (json.dumps(error), job_key, seq),
            )
            step = conn.execute(
                "SELECT name, attempts FROM steps WHERE job_key = ? AND seq = ?", (job_key, seq)
            ).fetchone()
            self._event(conn, "step_failed", job_key, step=step["name"] if step else None,
                        attempt=step["attempts"] if step else None, failure=kind,
                        error_type=str(error.get("type", ""))[:120] or None, to_state="SKIP")

    def release(self, job_key: str, owner: str) -> bool:
        """Hand a running job back to the queue between steps (graceful stop)."""
        with self.tx() as conn:
            row = self._owned(conn, job_key, owner)
            if row is None:
                return False
            self._move(conn, row, RETRY_WAIT, lease_owner=None, lease_until=None,
                       next_run_at=self.clock.now())
            self._event(conn, "released", job_key)
        return True

    def defer(self, job_key: str, owner: str, next_run_at: float, *, reason: str) -> bool:
        """Hand a running job back to be tried again at `next_run_at`, after a failure that
        is not a step's own (an error inside the worker). An attempt that had begun is
        recorded as failed."""
        with self.tx() as conn:
            row = self._owned(conn, job_key, owner)
            if row is None:
                return False
            conn.execute(
                "UPDATE steps SET state = 'FAILED', last_error_json = ? "
                "WHERE job_key = ? AND seq = ? AND state = 'RUNNING'",
                (json.dumps({"type": "InternalError", "reason": reason[:200]}), job_key, row["cursor"]),
            )
            self._move(conn, row, RETRY_WAIT, lease_owner=None, lease_until=None, next_run_at=next_run_at)
            self._event(conn, "deferred", job_key, error_type=reason[:120])
        return True

    def step_progress(self, job_key: str, seq: int, fraction: float) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE steps SET progress = ? WHERE job_key = ? AND seq = ?",
                (max(0.0, min(1.0, float(fraction))), job_key, seq),
            )
            self._touch(conn, job_key)

    def step_set_ids(
        self, job_key: str, seq: int, session_id: str | None, run_id: str | None,
        thread_id: str | None,
    ) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE steps SET session_id = ?, run_id = ?, thread_id = ? "
                "WHERE job_key = ? AND seq = ?",
                (session_id, run_id, thread_id, job_key, seq),
            )
