"""A real worker process for kill, suspend and shutdown tests.

usage: worker_proc.py <store.db>
env:   STEP_SLEEP (real seconds step b sleeps), WORKER_GRACE (real seconds),
       OUTLAST_CLOCK_SPEED, OUTLAST_CRASH_AT, OUTLAST_CRASH_HIT
Every call of a step function is recorded in table `calls`, outside the step's transaction.
"""

import os
import sys
import time

from outlast.store import JobStore
from outlast.worker import Worker
from outlast.workflow import Registry, step, workflow

store = JobStore(sys.argv[1])
setup = store.connection()
setup.execute("CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, job_key TEXT, note TEXT)")
setup.execute(
    "CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, job_key TEXT, step TEXT, "
    "attempt INTEGER, pid INTEGER)"
)
registry = Registry()


def called(ctx) -> None:
    store.connection().execute(
        "INSERT INTO calls (job_key, step, attempt, pid) VALUES (?,?,?,?)",
        (ctx.job_key, ctx.step, ctx.attempt, os.getpid()),
    )


@workflow("crash.flow", registry=registry)
class Flow:
    @step
    def a(ctx):
        called(ctx)
        return {"a": 1}

    @step
    def b(ctx):
        called(ctx)
        time.sleep(float(os.environ.get("STEP_SLEEP", "0")))
        return {"b": 2}

    @step
    def commit(ctx):
        called(ctx)
        return ctx.effect(
            f"ledger:{ctx.job_key}",
            lambda conn: conn.execute(
                "INSERT INTO ledger (job_key, note) VALUES (?, ?)", (ctx.job_key, ctx.input["text"])
            ).rowcount,
        )


worker = Worker(
    store, registry, poll_interval=0.02, grace_seconds=float(os.environ.get("WORKER_GRACE", "5"))
)
print("ready", flush=True)
worker.run_forever()
