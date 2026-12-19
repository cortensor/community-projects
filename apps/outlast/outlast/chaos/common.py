"""What every arm of the benchmark shares: the token, the schedule intake, signal handling."""

from __future__ import annotations

import argparse
import json
import signal
import threading
from pathlib import Path

from outlast.chaos.faults import JobSpec, Schedule
from outlast.clock import Clock

TOKEN = "chaos-benchmark-" + "t" * 24  # the benchmark never leaves 127.0.0.1
WORKER = "chaos.office"
POOL = 8  # Outlast's worker pool, set to A2A's own default of 8 job threads
CALL_TIMEOUT = 600.0  # a model call is abandoned after this long, in every arm (clock seconds)
OP_TIMEOUT = 0.3      # an A2A request is abandoned after this long, in every arm (real seconds)
DEADLINE = 7200.0     # baselines: a job not finished after this long is tried again (clock seconds)


# Who submits, and the agent name each one uses. "a2" is a second outbox (or to-do list) of
# sender a, with no record of what a sent: its submissions are the duplicates. It lives in
# the same sender process as a and dies with it. "b" is a different sender: a key it reuses
# is a conflict.
SUBMITTERS = {"a": "chaos.field.a", "a2": "chaos.field.a", "b": "chaos.field.b"}


def sender_name(submitter: str) -> str:
    return SUBMITTERS[submitter]


class Intake:
    """Hands each scheduled submission to the sender once its time has come.

    A restarted sender is offered every past submission again, so taking one in must be
    idempotent. This makes the list of things to do crash-safe in every arm alike: no arm
    is charged for a submission its sender was dead for.
    """

    def __init__(self, schedule_path: str | Path, t0: float, clock: Clock) -> None:
        self.jobs: tuple[JobSpec, ...] = Schedule.from_json(json.loads(Path(schedule_path).read_text())).jobs
        self.t0 = t0
        self.clock = clock
        self._next = 0

    def due(self) -> list[JobSpec]:
        elapsed = self.clock.now() - self.t0
        out = []
        while self._next < len(self.jobs) and self.jobs[self._next].at <= elapsed:
            out.append(self.jobs[self._next])
            self._next += 1
        return out


def stop_event() -> threading.Event:
    asked = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: asked.set())
    return asked


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="One process of one benchmark arm.")
    p.add_argument("--arm", required=True, choices=["baseline1", "baseline2", "outlast"])
    p.add_argument("--role", required=True, choices=["worker", "sender"])
    p.add_argument("--dir", required=True, type=Path)
    p.add_argument("--port", type=int, default=0, help="worker: port to listen on")
    p.add_argument("--url", default="", help="sender: the worker's address")
    p.add_argument("--provider", default="", help="worker: the model provider's base URL")
    p.add_argument("--schedule", default="", help="sender: schedule file")
    p.add_argument("--t0", type=float, default=0.0, help="sender: clock time the run started")
    p.add_argument("--steps", type=int, default=3)
    p.add_argument("--stale", type=int, default=1, help="A2A stale-heartbeat limit, real seconds")
    p.add_argument("--call-timeout", type=float, default=CALL_TIMEOUT, help="model call timeout, clock seconds")
    p.add_argument("--op-timeout", type=float, default=OP_TIMEOUT, help="A2A request timeout, real seconds")
    p.add_argument("--deadline", type=float, default=DEADLINE, help="baselines: give a job this long, clock seconds")
    p.add_argument("--view", action="store_true", help="outlast sender: live view on")
    return p
