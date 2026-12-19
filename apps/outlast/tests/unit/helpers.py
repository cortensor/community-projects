"""Small helpers shared by the in-process worker tests."""

from __future__ import annotations

import time

from outlast.clock import Clock
from outlast.store import JobStore
from outlast.worker import Worker
from outlast.workflow import Registry

LEDGER = "CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, job_key TEXT, note TEXT)"


class Bench:
    """A store, a registry and a worker on a clock sped up 2000x (5 s backoff = 2.5 ms)."""

    def __init__(self, tmp_path, *, speed: float = 2000, **worker_kw):
        self.clock = Clock(speed)
        self.path = tmp_path / "jobs.db"
        self.store = JobStore(self.path, clock=self.clock)
        self.store.connection().execute(LEDGER)
        self.registry = Registry()
        self.worker_kw = {"poll_interval": 0.01, "grace_seconds": 2.0, "seed": 1, **worker_kw}
        self.worker: Worker | None = None

    def start(self) -> Worker:
        self.worker = Worker(self.store, self.registry, **self.worker_kw)
        self.worker.start()
        return self.worker

    def stop(self, grace_seconds: float | None = None) -> None:
        if self.worker is not None:
            self.worker.stop(grace_seconds)
            self.worker = None

    def submit(self, key: str = "k1", method: str = "wf", **input):
        result = self.store.accept(key, "field", method, input or {"text": "hello"})
        if self.worker is not None:
            self.worker.wake()
        return result

    def wait(self, key: str, *states: str, timeout: float = 8.0):
        deadline = time.monotonic() + timeout
        while True:
            job = self.store.get(key)
            if job is not None and job.state in states:
                return job
            if time.monotonic() > deadline:
                raise AssertionError(
                    f"{key} is {job.state if job else None}, wanted {states}; error={job.error if job else None}; "
                    f"events={[e.kind for e in self.store.events(job_key=key)]}"
                )
            time.sleep(0.005)

    def ledger(self) -> list[tuple[str, str]]:
        rows = self.store.connection().execute("SELECT job_key, note FROM ledger ORDER BY id")
        return [(r[0], r[1]) for r in rows]

    def close(self) -> None:
        self.stop(0.5)
        self.store.close()
