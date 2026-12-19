"""The two stock-A2A arms: OpenMinion's A2A jobs used directly, with no Outlast code between.

This module imports `openminion.modules.a2a` on purpose (it is one of the two places
allowed to): its job is to run the transport exactly as shipped.

Both arms
    worker   A2ARuntime + A2AHTTPServer (8 job threads, A2A's default). The job handler makes
             all K model calls in one go and then writes the ledger row.
    sender   a durable to-do table. Each entry is started with `job.start` and followed with
             `job.status`, with the same backoff Outlast's sender uses. A job that fails,
             or has not finished within the deadline, is tried again.

baseline1  "same-key retry". The idempotency key is the business key, which is what the key
           is for. A retry sends the same key again. Gives up after RETRIES retries.
baseline2  "fresh-key retry with its own duplicate guard". Each try uses a new key
           (<sender>:<business_key>#<try>), retries never stop, and the handler looks the
           business key up in the ledger before the model calls and again inside the insert
           transaction, answering "duplicate" or "conflict" instead of writing twice. The
           sender's name is in the key because A2A's job replay ignores who is asking.

Where a choice had to be made, the baselines got the benefit of it: the to-do table is
crash-safe, unreachable is never counted as a failed try, and a request that hangs is
abandoned after the same wait Outlast allows itself (OpenMinion's own job_status timeout is
30 real seconds, which the sped-up clock would turn into hours).
"""

from __future__ import annotations

import concurrent.futures
import json
import random
import sqlite3
import time
from pathlib import Path

from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage.memory import MemoryAuditStore
from openminion.modules.a2a.storage.store import SQLiteStateStore
from openminion.modules.a2a.transport import HTTPTransport
from openminion.modules.a2a.transport.http_server import A2AHTTPServer

from outlast.backoff import Backoff
from outlast.chaos import workload
from outlast.chaos.common import POOL, TOKEN, WORKER, Intake, sender_name, stop_event
from outlast.clock import Clock
from outlast.hashing import canonical_json, input_sha256

RETRIES = 5  # baseline1: retries after the first try
BELIEF = {"done": "done", "conflict": "conflict", "gave_up": "gave_up"}
_TODO_SQL = """
CREATE TABLE IF NOT EXISTS todo (
    submitter TEXT NOT NULL, business_key TEXT NOT NULL, input_json TEXT NOT NULL,
    input_sha256 TEXT NOT NULL, state TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 1,
    task_id TEXT, started_at REAL, polls INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL, PRIMARY KEY (submitter, business_key)
)
"""


def _open(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


# ---- worker ---------------------------------------------------------------------------------


def run_worker(args) -> None:
    clock = Clock()
    guard = args.arm == "baseline2"
    ledger_path = args.dir / "ledger.db"
    _open(ledger_path).execute(workload.LEDGER_SQL)
    attempts = workload.inner_attempts()
    timeout = clock.real(args.call_timeout)

    def verdict(conn: sqlite3.Connection, key: str, sha: str) -> dict | None:
        row = conn.execute("SELECT input_sha256 FROM chaos_ledger WHERE business_key = ?", (key,)).fetchone()
        if row is None:
            return None
        return {"ok": row[0] == sha, "duplicate": row[0] == sha, "conflict": row[0] != sha}

    def job(envelope, cancel_event=None) -> dict:
        key, payload = envelope.params["business_key"], envelope.params["input"]
        sha = input_sha256(workload.METHOD, payload)
        conn = _open(ledger_path)
        try:
            if guard and (seen := verdict(conn, key, sha)) is not None:
                return seen
            workload.run_one_shot(args.provider, payload, steps=args.steps, attempts=attempts, timeout=timeout)
            conn.execute("BEGIN IMMEDIATE")
            if guard and (seen := verdict(conn, key, sha)) is not None:
                conn.execute("ROLLBACK")
                return seen
            conn.execute(workload.INSERT_SQL, (key, sha, clock.now()))
            conn.execute("COMMIT")
            return {"ok": True, "duplicate": False, "conflict": False}
        finally:
            conn.close()

    runtime = A2ARuntime(
        state_store=SQLiteStateStore(str(args.dir / "a2a.db")), audit_store=MemoryAuditStore(),
        recovery_stale_heartbeat_sec=args.stale, max_workers=POOL,
    )
    runtime.register_agent(WORKER, ["chaos."], lambda envelope: {}, job_handler=job)
    server = A2AHTTPServer(("127.0.0.1", args.port), runtime=runtime, token=TOKEN)
    print(f"port {server.server_address[1]}", flush=True)
    server.serve_forever()


# ---- sender ---------------------------------------------------------------------------------


class _NoAnswer(Exception):
    pass


class Sender:
    def __init__(self, args, clock: Clock) -> None:
        self.arm = args.arm
        self.clock = clock
        self.deadline = args.deadline
        self.op_timeout = args.op_timeout
        self.db = _open(args.dir / "todo.db")
        self.db.execute(_TODO_SQL)
        self.transport = HTTPTransport(args.url, TOKEN)
        self.backoff = Backoff(5.0, 300.0)
        self.rng = random.Random()
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._pending: concurrent.futures.Future | None = None

    def take(self, job) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO todo (submitter, business_key, input_json, input_sha256, state, next_at) "
            "VALUES (?,?,?,?,?,?)",
            (job.submitter, job.business_key, canonical_json(job.input),
             input_sha256(workload.METHOD, job.input), "todo", self.clock.now()),
        )

    def _bounded(self, fn, *call_args):
        """Run one A2A request, waiting no longer than op_timeout. A request still hanging
        from before means the link is still down."""
        if self._pending is not None and not self._pending.done():
            raise _NoAnswer("an earlier request is still hanging")
        self._pending = self._pool.submit(fn, *call_args)
        try:
            return self._pending.result(timeout=self.op_timeout)
        except concurrent.futures.TimeoutError:
            raise _NoAnswer("timed out") from None
        except A2AError as exc:
            if exc.__cause__ is not None or "status_code" in exc.details:
                raise _NoAnswer(exc.message) from exc
            raise

    def _set(self, row, **fields) -> None:
        names = ", ".join(f"{name} = ?" for name in fields)
        self.db.execute(f"UPDATE todo SET {names} WHERE submitter = ? AND business_key = ?",
                        (*fields.values(), row["submitter"], row["business_key"]))

    def _failed_try(self, row, now: float) -> None:
        tries = row["tries"] + 1
        if self.arm == "baseline1" and tries > 1 + RETRIES:
            self._set(row, state="gave_up")
        else:
            self._set(row, state="todo", tries=tries, task_id=None, polls=0,
                      next_at=now + self.backoff.delay(min(tries, 8), self.rng))

    def tick(self) -> None:
        now = self.clock.now()
        due = self.db.execute(
            "SELECT * FROM todo WHERE state IN ('todo','started') AND next_at <= ? ORDER BY next_at LIMIT 50", (now,)
        ).fetchall()
        for row in due:
            try:
                self._handle(row, self.clock.now())
            except _NoAnswer:
                failures = row["failures"] + 1
                self._set(row, failures=failures,
                          next_at=self.clock.now() + self.backoff.delay(min(failures, 8), self.rng))

    def _handle(self, row, now: float) -> None:
        if row["state"] == "todo":
            who = sender_name(row["submitter"])
            key = row["business_key"] if self.arm == "baseline1" else f"{who}:{row['business_key']}#{row['tries']}"
            envelope = Envelope.new(
                from_agent=who, to_agent=WORKER, to_capability=None,
                type="job.start", method=workload.METHOD, idempotency_key=key,
                params={"business_key": row["business_key"], "input": json.loads(row["input_json"])},
                timeout_ms=int(self.op_timeout * 1000),
            )
            try:
                task = self._bounded(self.transport.job_start, envelope)
            except A2AError as exc:  # refused before any work began: not a failed try
                raise _NoAnswer(exc.message) from exc
            self._set(row, state="started", task_id=task, started_at=now, polls=0, failures=0,
                      next_at=now + self.backoff.delay(1, self.rng))
            return
        try:
            job = self._bounded(self.transport.job_status, row["task_id"])
        except A2AError:
            self._failed_try(row, now)  # the worker no longer knows the task
            return
        result = job.result_inline if isinstance(job.result_inline, dict) else {}
        if job.state == "SUCCESS":
            self._set(row, state="conflict" if result.get("conflict") else "done", failures=0)
        elif job.state in ("FAILED", "CANCELED") or now - (row["started_at"] or now) > self.deadline:
            self._failed_try(row, now)
        else:
            polls = row["polls"] + 1
            self._set(row, polls=polls, failures=0, next_at=now + self.backoff.delay(min(polls + 1, 8), self.rng))


def run_sender(args) -> None:
    clock = Clock()
    asked = stop_event()
    sender = Sender(args, clock)
    intake = Intake(args.schedule, args.t0, clock)
    print("ready", flush=True)
    while not asked.is_set():
        for job in intake.due():
            sender.take(job)
        sender.tick()
        time.sleep(0.02)


# ---- what the runner reads afterwards ---------------------------------------------------------


def _read(path: Path, sql: str) -> list:
    if not path.exists():
        return []
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30.0)
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def beliefs(directory: Path) -> list[tuple[str, str, str, str]]:
    """(submitter, business_key, input_sha256, belief) for every submission taken in."""
    rows = _read(directory / "todo.db", "SELECT submitter, business_key, input_sha256, state FROM todo")
    return [(who, key, sha, BELIEF.get(state, "trying")) for who, key, sha, state in rows]


def ledger_rows(directory: Path) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in _read(directory / "ledger.db", "SELECT business_key, input_sha256 FROM chaos_ledger")]


def settings() -> dict:
    return {
        "inner_attempts_per_model_call": workload.inner_attempts(),
        "inner_attempts_source": "openminion.modules.llm.config.RetryConfig().max_retries + 1",
        "a2a_job_threads": POOL,
        "baseline1_retries": RETRIES,
        "baseline2_retries": "unlimited",
        "poll_backoff": "5 s doubling to 300 s, full jitter (same as Outlast's sender)",
    }


def ledger_times(directory: Path) -> list[tuple[str, float]]:
    """(business_key, clock time the row was written) per ledger row."""
    return [(r[0], r[1]) for r in _read(directory / "ledger.db", "SELECT business_key, written_at FROM chaos_ledger")]


def sender_states(directory: Path) -> dict[str, int]:
    """How the sender's to-do entries ended: state -> rows."""
    return dict(_read(directory / "todo.db", "SELECT state, count(*) FROM todo GROUP BY state"))
