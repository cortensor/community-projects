"""Kill, suspend and stop a real worker process; the ledger must end with exactly one row."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from outlast.store import JobStore
from outlast.testing import crash, procs

pytestmark = pytest.mark.slow

WORKER = str(Path(__file__).with_name("worker_proc.py"))

# (crash point, which time it is reached): three steps, so most points can be hit 3 times.
CASES = [
    (point, hit)
    for point in ("step.started", "step.fn_returned", "step.before_commit", "step.committed")
    for hit in (1, 2, 3)
] + [("effect.applied", 1), ("job.before_final", 1)]


class Rig:
    def __init__(self, tmp_path, speed: str = "1"):
        self.path = tmp_path / "jobs.db"
        self.speed = speed
        self.store = JobStore(self.path)
        self.store.accept("k1", "field", "crash.flow", {"text": "12 birds die"})

    def spawn(self, **env: str) -> procs.Proc:
        return procs.spawn([sys.executable, WORKER, str(self.path)],
                           env={"OUTLAST_CLOCK_SPEED": self.speed, **env})

    def wait_done(self, timeout: float = 20.0):
        return procs.wait_until(
            lambda: (job := self.store.get("k1")).state == "DONE" and job, timeout,
            message=f"k1 DONE (is {self.store.get('k1').state}, {self.store.get('k1').error})",
        )

    def ledger(self) -> list[str]:
        return [r[0] for r in self.store.connection().execute("SELECT note FROM ledger")]

    def calls(self) -> list[tuple[str, int]]:
        rows = self.store.connection().execute("SELECT step, pid FROM calls ORDER BY id")
        return [(r[0], r[1]) for r in rows]


def test_crash_cases_cover_every_point():
    assert {point for point, _ in CASES} == set(crash.POINTS)


@pytest.mark.parametrize(("point", "hit"), CASES)
def test_kill_at_every_point_ends_with_one_ledger_row(tmp_path, point, hit):
    rig = Rig(tmp_path)
    first = rig.spawn(OUTLAST_CRASH_AT=point, OUTLAST_CRASH_HIT=str(hit))
    assert first.wait_exit(20) == -9, first.output()  # died by SIGKILL at the crash point
    finished_before = {s.name for s in rig.store.steps("k1") if s.state == "DONE"}
    killed_after_last_commit = rig.store.get("k1").state == "DONE"

    second = rig.spawn()
    job = rig.wait_done()
    assert job.result == 1  # the effect's receipt: one row written
    assert rig.ledger() == ["12 birds die"]
    rerun = {name for name, pid in rig.calls() if pid == second.pid}
    assert not (rerun & finished_before), f"finished steps ran again: {rerun & finished_before}"
    assert killed_after_last_commit == (point == "step.committed" and hit == 3)


def test_sigstop_sigcont_resumes(tmp_path):
    """A closed laptop: the process is frozen for a long while, then carries on where it was.
    Nothing takes the job away meanwhile: no other worker may run on this store."""
    rig = Rig(tmp_path, speed="100")  # frozen for 3 s real = 5 simulated minutes
    worker = rig.spawn(STEP_SLEEP="1.0")
    procs.wait_until(lambda: [s for s in rig.store.steps("k1") if s.name == "b" and s.state == "RUNNING"],
                     message="step b running")
    worker.suspend()
    time.sleep(3.0)
    assert rig.store.get("k1").state == "RUNNING" and rig.ledger() == []
    worker.resume()
    rig.wait_done()
    assert rig.ledger() == ["12 birds die"]
    assert [name for name, _ in rig.calls()] == ["a", "b", "commit"]


def test_sigterm_exits_within_grace_and_job_finishes_after_restart(tmp_path):
    rig = Rig(tmp_path)
    worker = rig.spawn(STEP_SLEEP="30", WORKER_GRACE="1.0")
    procs.wait_until(lambda: [s for s in rig.store.steps("k1") if s.name == "b" and s.state == "RUNNING"],
                     message="step b running")
    began = time.monotonic()
    worker.terminate()
    assert worker.wait_exit(8) == 0, worker.output()
    assert time.monotonic() - began < 5.0
    assert rig.store.get("k1").state == "RUNNING" and rig.ledger() == []  # abandoned mid-step

    second = rig.spawn(STEP_SLEEP="0")
    rig.wait_done()
    assert rig.ledger() == ["12 birds die"]
    assert [name for name, pid in rig.calls() if pid == second.pid] == ["b", "commit"]


def test_second_worker_process_is_refused(tmp_path):
    rig = Rig(tmp_path)
    rig.spawn(STEP_SLEEP="5")
    second = procs.spawn([sys.executable, WORKER, str(rig.path)], wait_ready=False)
    assert second.wait_exit(10) not in (0, None)
    assert "WorkerAlreadyRunning" in second.output()
