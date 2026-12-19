"""The Outlast arm: a worker (job store, worker pool, A2A endpoint) and a sender process
holding one outbox per submitter, each with its own deliverer."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from outlast.a2a_adapter import A2AClient, A2AWorkerEndpoint
from outlast.chaos import workload
from outlast.chaos.common import POOL, SUBMITTERS, TOKEN, WORKER, Intake, sender_name, stop_event
from outlast.clock import Clock
from outlast.deliverer import Deliverer
from outlast.outbox import Outbox
from outlast.service import JobService
from outlast.store import JobStore
from outlast.worker import Worker
from outlast.workflow import Registry

BELIEF = {"DONE": "done", "CONFLICT": "conflict", "REJECTED": "gave_up", "CANCELLED": "gave_up", "DEAD": "gave_up"}


def run_worker(args) -> None:
    clock = Clock()
    store = JobStore(args.dir / "jobs.db", clock=clock)
    store.connection().execute(workload.LEDGER_SQL)
    registry = Registry()
    workload.register_brief(
        registry, provider_url=args.provider, steps=args.steps, attempts=workload.inner_attempts(),
        timeout=clock.real(args.call_timeout), clock=clock,
    )
    worker = Worker(store, registry, pool_size=POOL, poll_interval=0.02, grace_seconds=1.0)
    endpoint = A2AWorkerEndpoint(
        JobService(store, worker), agent_id=WORKER, a2a_db=args.dir / "a2a.db", token=TOKEN,
        port=args.port, heartbeat_interval=0.2, stale_heartbeat_sec=args.stale,
    )
    asked = stop_event()
    worker.start()
    endpoint.start()
    print(f"port {endpoint.port}", flush=True)
    while not asked.wait(0.2):
        pass
    endpoint.stop()
    worker.stop()


def run_sender(args) -> None:
    clock = Clock()
    asked = stop_event()
    boxes, deliverers = {}, []
    for submitter in SUBMITTERS:
        box = Outbox(args.dir / f"outbox-{submitter}.db", sender=sender_name(submitter), clock=clock)
        client = A2AClient(args.url, TOKEN, from_agent=sender_name(submitter), to_agent=WORKER,
                           timeout_ms=int(args.op_timeout * 1000))
        deliverer = Deliverer(box, client, live_view=args.view, tick_interval=0.02)
        deliverer.start()
        boxes[submitter] = box
        deliverers.append(deliverer)
    intake = Intake(args.schedule, args.t0, clock)
    print("ready", flush=True)
    while not asked.is_set():
        for job in intake.due():
            boxes[job.submitter].submit(job.business_key, workload.METHOD, job.input)
        time.sleep(0.02)
    for deliverer in deliverers:
        deliverer.stop()


def _read(path: Path, sql: str) -> list:
    if not path.exists():
        return []
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30.0)
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []  # the table is not there yet
    finally:
        conn.close()


def beliefs(directory: Path) -> list[tuple[str, str, str, str]]:
    """(submitter, business_key, input_sha256, belief) for every submission taken in."""
    out = []
    for submitter in SUBMITTERS:
        rows = _read(directory / f"outbox-{submitter}.db", "SELECT job_key, input_sha256, state FROM outbox")
        out += [(submitter, key, sha, BELIEF.get(state, "trying")) for key, sha, state in rows]
    return out


def ledger_rows(directory: Path) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in _read(directory / "jobs.db", "SELECT business_key, input_sha256 FROM chaos_ledger")]


def ledger_times(directory: Path) -> list[tuple[str, float]]:
    """(business_key, clock time the row was written) per ledger row."""
    return [(r[0], r[1]) for r in _read(directory / "jobs.db", "SELECT business_key, written_at FROM chaos_ledger")]


def sender_states(directory: Path) -> dict[str, int]:
    """How the senders' own records ended, over every outbox: state -> rows."""
    counts: dict[str, int] = {}
    for submitter in SUBMITTERS:
        for state, rows in _read(directory / f"outbox-{submitter}.db", "SELECT state, count(*) FROM outbox GROUP BY state"):
            counts[state] = counts.get(state, 0) + rows
    return counts
