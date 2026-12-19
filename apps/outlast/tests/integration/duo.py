"""Both sides in one process, joined by real OpenMinion A2A HTTP: a worker with its
endpoint, and an outbox with its deliverer."""

from __future__ import annotations

import threading
import time

from outlast.a2a_adapter import A2AClient, A2AWorkerEndpoint
from outlast.deliverer import Deliverer
from outlast.outbox import Outbox
from outlast.service import JobService
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

TOKEN = "duo-token-" + "x" * 24


class Duo:
    def __init__(self, tmp_path, *, speed: float = 2000, live_view: bool = False, pool_size: int = 2,
                 stale: int = 300, heartbeat_interval: float = 0.1, watch_max_seconds: float = 120.0,
                 step_seconds: float = 0.0):
        self.tmp_path = tmp_path
        self.bench = Bench(tmp_path, speed=speed, pool_size=pool_size)
        self.gate = threading.Event()
        self.gate.set()
        duo = self

        @workflow("ledger.ingest", registry=self.bench.registry)
        class Ingest:
            @step
            def read(ctx):
                duo.gate.wait(30)
                time.sleep(step_seconds)
                return {"text": ctx.input["text"]}

            @step
            def commit(ctx):
                return ctx.effect(
                    f"ledger:{ctx.job_key}",
                    lambda conn: conn.execute(
                        "INSERT INTO ledger (job_key, note) VALUES (?, ?)", (ctx.job_key, ctx.input["text"])
                    ).rowcount,
                )

        worker = self.bench.start()
        self.service = JobService(self.bench.store, worker)
        self.endpoint = A2AWorkerEndpoint(
            self.service, agent_id="farm.office", a2a_db=tmp_path / "a2a.db", token=TOKEN, port=0,
            heartbeat_interval=heartbeat_interval, stale_heartbeat_sec=stale,
            watch_max_seconds=watch_max_seconds,
        )
        self.endpoint.start()
        self.client = A2AClient(f"http://127.0.0.1:{self.endpoint.port}", TOKEN,
                                from_agent="farm.field", to_agent="farm.office", timeout_ms=5000)
        self.outbox = Outbox(tmp_path / "outbox.db", sender="farm.field", clock=self.bench.clock)
        self.finals: list = []
        self.progress: list = []
        self.deliverer = Deliverer(
            self.outbox, self.client, live_view=live_view, tick_interval=0.02, seed=5,
            on_final=lambda key, outcome: self.finals.append((key, outcome.state, outcome.result)),
            on_progress=lambda key, step_name, fraction: self.progress.append((key, step_name, fraction)),
        )
        self.deliverer.start()

    def submit(self, key: str, text: str = "12 birds die") -> None:
        self.outbox.submit(key, "ledger.ingest", {"text": text})

    def wait_outbox(self, key: str, *states: str, timeout: float = 15.0):
        deadline = time.monotonic() + timeout
        while True:
            row = self.outbox.get(key)
            if row is not None and row.state in states:
                return row
            if time.monotonic() > deadline:
                raise AssertionError(f"{key}: outbox {row.state if row else None} ({row.last_error if row else ''}), "
                                     f"wanted {states}; worker job: {self.bench.store.get(key)}")
            time.sleep(0.01)

    def wait_finals(self, count: int, timeout: float = 10.0) -> list:
        """The final callback fires just after the outbox row settles, on the deliverer's
        thread. Wait for `count` of them before reading the list."""
        deadline = time.monotonic() + timeout
        while len(self.finals) < count:
            assert time.monotonic() < deadline, f"{len(self.finals)} final callbacks, wanted {count}"
            time.sleep(0.01)
        return sorted(self.finals)

    def a2a_open_jobs(self) -> list:
        return self.endpoint.runtime.list_jobs({"states": ["PENDING", "RUNNING"], "limit": 500})

    def close(self) -> None:
        self.gate.set()
        self.deliverer.stop()
        self.endpoint.stop()
        self.outbox.close()
        self.bench.close()
