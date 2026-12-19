"""Runs one arm of the benchmark through one schedule and judges the outcome.

A run has a fault phase (jobs arrive; the schedule's faults strike) and a settle phase (no
more faults; whatever is unfinished gets `settle` more simulated seconds). Then both
processes are stopped and the oracle classifies every business key from the ledger and
from what the sender believes.

Everything runs on this machine against a simulated provider, on a clock sped up `speed`
times. OpenMinion's A2A layer keeps real time and takes its stale-heartbeat limit in whole
seconds, never less than one. It is given 1 real second, which is `speed` simulated seconds:
at the default speed of 300 that is 300 s, the limit OpenMinion ships with. What the machine
really does (starting a process, writing to disk) is not sped up, so it counts `speed`-fold.

The simulated clock is the machine's clock, sped up. If the machine sleeps during a run the
clock leaps, every remaining fault fires at once and the settle time is gone, so the run
says nothing. ClockWatch notices; run_one sets such an attempt aside and runs it again.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
from collections import Counter
from importlib.metadata import version
from pathlib import Path

from outlast.chaos import baseline, outlast_arm, workload
from outlast.chaos.common import CALL_TIMEOUT, DEADLINE, OP_TIMEOUT, POOL
from outlast.chaos.faults import Schedule, build_schedule
from outlast.chaos.flaky_provider import FlakyProvider
from outlast.chaos.oracle import Oracle, merge_beliefs, summarize
from outlast.chaos.partition import Partition
from outlast.clock import Clock
from outlast.hashing import input_sha256
from outlast.testing import procs
from outlast.testing.bystander import a2actl_agents_list

ARMS = {  # name -> (process arm, live view)
    "baseline1": ("baseline1", False),
    "baseline2": ("baseline2", False),
    "outlast": ("outlast", False),
    "outlast_view": ("outlast", True),
}
STATS = Path(__file__).resolve().parents[2] / "research" / "portal-stats-7d-2026-12-17.json"


class HostClockJumped(RuntimeError):
    """The machine's clock moved against its uptime during a run: it slept, or its time was set."""


class ClockWatch:
    """Compares wall time with uptime, which stands still while a machine sleeps."""

    def __init__(self, limit: float = 0.5, wall=time.time, uptime=time.monotonic) -> None:
        self.limit = limit
        self._wall, self._uptime = wall, uptime
        self._wall0, self._uptime0 = wall(), uptime()

    def drift(self) -> float:
        return (self._wall() - self._wall0) - (self._uptime() - self._uptime0)

    def check(self) -> None:
        drift = self.drift()
        if abs(drift) > self.limit:
            raise HostClockJumped(f"the machine's clock moved {drift:+.1f} s against its uptime (did it sleep?)")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_provider(spec: str, seed: int, clock: Clock, stats: Path = STATS) -> FlakyProvider:
    if spec == "replay":
        return FlakyProvider(seed=seed, clock=clock, replay_path=stats)
    if spec.startswith("fixed:"):
        return FlakyProvider(seed=seed, clock=clock, fail_rate=float(spec.split(":", 1)[1]))
    raise ValueError(f"provider must be 'replay' or 'fixed:<rate>', not {spec!r}")


class Stage:
    """The two processes of an arm, the link between them, and the faults applied to them."""

    def __init__(self, arm: str, directory: Path, schedule_path: Path, provider_url: str, *,
                 speed: float, steps: int, stale: int) -> None:
        self.base, self.view = ARMS[arm]
        self.dir = directory
        self.env = {"OUTLAST_CLOCK_SPEED": str(speed)}
        self.port = free_port()
        self.link = Partition("127.0.0.1", self.port)
        self.link.start()
        self.common = [sys.executable, "-m", "outlast.chaos.arm_proc", "--arm", self.base, "--dir", str(directory),
                       "--steps", str(steps), "--stale", str(stale)]
        self.worker_args = ["--role", "worker", "--port", str(self.port), "--provider", provider_url]
        self.sender_args = ["--role", "sender", "--url", f"http://127.0.0.1:{self.link.port}",
                            "--schedule", str(schedule_path)] + (["--view"] if self.view else [])
        self.stale = stale
        self.worker: procs.Proc | None = None
        self.sender: procs.Proc | None = None
        self.down = {"worker": 0, "sender": 0}
        self.frozen = 0
        self.cuts = 0
        self.applied: Counter = Counter()
        self.t0 = 0.0

    def _spawn(self, extra: list[str]) -> procs.Proc:
        last: Exception | None = None
        for _ in range(3):
            try:
                return procs.spawn(self.common + extra, env=self.env, timeout=30)
            except RuntimeError as exc:  # most often the port, not yet released by the process just killed
                last = exc
                time.sleep(0.2)
        raise RuntimeError(f"could not start {extra[:2]}: {last}")

    def start_worker(self) -> None:
        self.worker = self._spawn(self.worker_args)

    def start_sender(self) -> None:
        self.sender = self._spawn(self.sender_args + ["--t0", repr(self.t0)])

    def apply(self, action: str, mode: str = "") -> None:
        self.applied[action] += 1
        if action in ("kill_worker", "kill_sender"):
            who = action.split("_")[1]
            self.down[who] += 1
            proc = getattr(self, who)
            if proc is not None and proc.alive():
                proc.kill()
        elif action in ("start_worker", "start_sender"):
            who = action.split("_")[1]
            self.down[who] -= 1
            if self.down[who] == 0:
                self.start_worker() if who == "worker" else self.start_sender()
                if who == "worker" and self.frozen:
                    self.worker.suspend()  # a freeze that is still on covers the new process too
        elif action == "suspend_worker":
            self.frozen += 1
            if self.worker is not None and self.worker.alive():
                self.worker.suspend()
        elif action == "resume_worker":
            self.frozen -= 1
            if self.frozen == 0 and self.worker is not None and self.worker.alive():
                self.worker.resume()
        elif action == "partition":
            self.cuts += 1
            getattr(self.link, mode)()
        elif action == "heal":
            self.cuts -= 1
            if self.cuts == 0:
                self.link.heal()
        elif action == "bystander":
            work = self.dir / "bystander"
            work.mkdir(exist_ok=True)
            threading.Thread(target=a2actl_agents_list, args=(self.dir / "a2a.db", self.stale, work),
                             daemon=True).start()

    def stop(self) -> None:
        for proc in (self.sender, self.worker):
            if proc is not None and proc.alive():
                proc.resume()
                proc.terminate()
        for proc in (self.sender, self.worker):
            if proc is not None and proc.wait_exit(5) is None:
                proc.kill()
        self.link.stop()


def timeline(schedule: Schedule) -> list[tuple[float, str, str]]:
    """(at, action, mode) for every fault and for the end of every fault that lasts."""
    ends = {"kill_worker": "start_worker", "kill_sender": "start_sender",
            "suspend_worker": "resume_worker", "partition": "heal"}
    out = []
    for fault in schedule.events:
        out.append((fault.at, fault.kind, fault.mode))
        if fault.kind in ends:
            out.append((fault.at + fault.duration, ends[fault.kind], ""))
    return sorted(out, key=lambda item: item[0])


def run_arm(arm: str, schedule: Schedule, out_dir: Path, *, speed: float = 300.0, steps: int = 3,
            provider: str = "replay", settle: float = 86_400.0, stale: int = 1, stats: Path = STATS) -> dict:
    began = time.monotonic()
    clock = Clock(speed)
    directory = Path(out_dir) / arm
    if directory.exists() and any(directory.iterdir()):
        raise FileExistsError(f"{directory} already holds a run; give this one a folder of its own")
    directory.mkdir(parents=True, exist_ok=True)
    schedule_path = directory / "schedule.json"
    schedule_path.write_text(json.dumps(schedule.to_json()))
    module = outlast_arm if ARMS[arm][0] == "outlast" else baseline
    flaky = make_provider(provider, schedule.seed, clock, stats).start()
    stage = Stage(arm, directory, schedule_path, flaky.url, speed=speed, steps=steps, stale=stale)
    settled_after: float | None = None
    watch = ClockWatch()
    try:
        stage.start_worker()
        stage.t0 = clock.now() + speed * 1.5  # the run starts 1.5 real seconds from now
        stage.start_sender()
        for at, action, mode in timeline(schedule):
            clock.sleep(stage.t0 + at - clock.now())
            watch.check()
            stage.apply(action, mode)
        clock.sleep(stage.t0 + schedule.duration - clock.now())
        limit = stage.t0 + schedule.duration + settle
        while clock.now() < limit:
            watch.check()
            rows = module.beliefs(directory)
            if len(rows) == len(schedule.jobs) and all(belief != "trying" for *_, belief in rows):
                settled_after = clock.now() - stage.t0 - schedule.duration
                break
            time.sleep(0.25)
        watch.check()
    finally:
        stage.stop()
        flaky.stop()

    oracle = Oracle()
    for job in schedule.jobs:
        oracle.submitted(job.business_key, input_sha256(workload.METHOD, job.input))
    classified = oracle.classify(module.ledger_rows(directory), merge_beliefs(module.beliefs(directory)))
    counts = summarize(classified)
    due = {}
    for job in schedule.jobs:
        due[job.business_key] = min(job.at, due.get(job.business_key, job.at))
    took = sorted(round(max(0.0, written - stage.t0 - due[key]), 1)
                  for key, written in module.ledger_times(directory) if classified.get(key) == "completed")
    result = {
        "arm": arm,
        "seed": schedule.seed,
        "schedule_digest": schedule.digest(),
        "business_keys": len(classified),
        "submissions": dict(Counter(job.kind for job in schedule.jobs)),
        "counts": counts,
        "provider": {"mode": flaky.mode, "requests": flaky.requests, "failures": flaky.failures,
                     "requests_per_completed_key": round(flaky.requests / counts["completed"], 2)
                     if counts["completed"] else None},
        "phases": {"fault_clock_seconds": schedule.duration, "settle_limit_clock_seconds": settle,
                   "settled": settled_after is not None,
                   "settled_after_clock_seconds": None if settled_after is None else round(max(settled_after, 0.0), 1)},
        "faults_applied": {kind: stage.applied.get(kind, 0)
                           for kind in ("kill_worker", "kill_sender", "suspend_worker", "partition", "bystander")},
        "wall_seconds": round(time.monotonic() - began, 1),
        "settings": {
            "clock_speed": speed, "model_calls_per_job": steps, "a2a_stale_heartbeat_real_seconds": stale,
            "a2a_stale_heartbeat_clock_seconds": stale * speed, "outlast_worker_pool": POOL,
            "model_call_timeout_clock_seconds": CALL_TIMEOUT, "a2a_request_timeout_real_seconds": OP_TIMEOUT,
            "baseline_job_deadline_clock_seconds": DEADLINE,
            "live_view": ARMS[arm][1], "openminion": version("openminion"), "python": sys.version.split()[0],
            **baseline.settings(),
        },
        "not_completed": {key: kind for key, kind in sorted(classified.items()) if kind != "completed"},
        "sender_states": module.sender_states(directory),
        "seconds_to_record": took,
    }
    (directory / "result.json").write_text(json.dumps(result, indent=2))
    return result


def run_one(arm: str, seed: int, *, jobs: int, duration: float, out_dir: str, faults: bool = True,
            attempts: int = 3, **options) -> dict:
    """One arm against the schedule of one seed. Runs in a process of its own.

    faults=False is the control: the same jobs with no faults. An attempt during which the
    machine's clock jumped is moved aside as <arm>.void-<n> and the run is made again."""
    schedule = build_schedule(seed, jobs=jobs, duration=duration)
    if not faults:
        schedule = Schedule(schedule.seed, schedule.duration, (), schedule.jobs)
    base = Path(out_dir) / f"seed-{seed}"
    voided: list[str] = []
    for attempt in range(1, attempts + 1):
        try:
            result = run_arm(arm, schedule, base, **options)
        except HostClockJumped as exc:
            voided.append(str(exc))
            (base / arm).rename(base / f"{arm}.void-{attempt}")
            continue
        result["voided_attempts"] = voided
        (base / arm / "result.json").write_text(json.dumps(result, indent=2))
        return result
    raise HostClockJumped(f"{len(voided)} attempts in a row were set aside; the last: {voided[-1]}")
