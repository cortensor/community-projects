"""The worker side as a real process: job store, worker and A2A endpoint.

usage: office_proc.py <dir>
env:   OFFICE_PORT, OFFICE_TOKEN, OUTLAST_CLOCK_SPEED,
       STEP_SLEEP    real seconds step `read` sleeps
       FAIL_FIRST    step `read` raises a transient error on its first N attempts
       POOL          worker pool size (default 2)
       STALE         A2A stale-heartbeat limit, real seconds (default 300)
       SUBMIT_CRASH  before|after: die by SIGKILL inside the submit handler, once per <dir>
       OUTLAST_CRASH_AT / OUTLAST_CRASH_HIT  worker crash points
The ledger has no UNIQUE constraint, so a duplicate write would be visible.
"""

import os
import signal
import sys
import threading
import time
from pathlib import Path

from outlast.a2a_adapter import A2AWorkerEndpoint
from outlast.errors import Transient
from outlast.hashing import input_sha256
from outlast.service import JobService
from outlast.store import JobStore
from outlast.worker import Worker
from outlast.workflow import Registry, step, workflow

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
store = JobStore(root / "jobs.db")
store.connection().execute(
    "CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, job_key TEXT, input_sha256 TEXT, note TEXT)"
)
registry = Registry()
STEP_SLEEP = float(os.environ.get("STEP_SLEEP", "0"))
FAIL_FIRST = int(os.environ.get("FAIL_FIRST", "0"))


@workflow("ledger.ingest", registry=registry)
class Ingest:
    @step
    def read(ctx):
        if ctx.attempt <= FAIL_FIRST:
            raise Transient(f"provider down (attempt {ctx.attempt})")
        time.sleep(STEP_SLEEP)
        return {"text": ctx.input["text"]}

    @step
    def commit(ctx):
        return ctx.effect(
            f"ledger:{ctx.job_key}",
            lambda conn: conn.execute(
                "INSERT INTO ledger (job_key, input_sha256, note) VALUES (?,?,?)",
                (ctx.job_key, input_sha256(ctx.method, ctx.input), ctx.input["text"]),
            ).rowcount,
        )


class Service(JobService):
    """The real service, plus a way for a test to kill the process inside the submit handler."""

    def submit(self, params, from_agent):
        mode = os.environ.get("SUBMIT_CRASH")
        marker = root / "submit_crash.done"
        armed = mode in ("before", "after") and not marker.exists()
        if armed and mode == "before":
            marker.write_text("before")
            os.kill(os.getpid(), signal.SIGKILL)
        reply = super().submit(params, from_agent)
        if armed and mode == "after":
            marker.write_text("after")
            os.kill(os.getpid(), signal.SIGKILL)
        return reply


worker = Worker(store, registry, pool_size=int(os.environ.get("POOL", "2")), poll_interval=0.02,
                grace_seconds=2.0)
endpoint = A2AWorkerEndpoint(
    Service(store, worker), agent_id="farm.office", a2a_db=root / "a2a.db",
    token=os.environ["OFFICE_TOKEN"], port=int(os.environ.get("OFFICE_PORT", "0")),
    heartbeat_interval=0.5, stale_heartbeat_sec=int(os.environ.get("STALE", "300")),
)
asked = threading.Event()
for sig in (signal.SIGTERM, signal.SIGINT):
    signal.signal(sig, lambda *_: asked.set())
worker.start()  # takes the store's lock first: a second office on this directory stops here
endpoint.start()
print(f"port {endpoint.port}", flush=True)
while not asked.wait(0.5):
    pass
endpoint.stop()
worker.stop()
