"""The optional live view over A2A jobs: useful, bounded, and never needed for correctness."""

from __future__ import annotations

import time

import pytest

from outlast.testing.bystander import a2actl_agents_list
from tests.integration.duo import Duo


@pytest.fixture
def make(tmp_path):
    made = []

    def build(**kw) -> Duo:
        duo = Duo(tmp_path / f"duo{len(made)}", **kw)
        made.append(duo)
        return duo

    yield build
    for duo in made:
        duo.close()


def open_watch_older_than_stale_limit(duo: Duo, stale: float = 3.0):
    """Wait for the sender to open its watch, then until that A2A job is older than the
    stale limit, so only a heartbeat can keep it alive."""
    deadline = time.monotonic() + 10
    while not duo.a2a_open_jobs():
        assert time.monotonic() < deadline, "the sender never opened a watch"
        time.sleep(0.05)
    time.sleep(stale + 1.0)
    [watch] = duo.a2a_open_jobs()
    return watch


def test_watch_reports_step_and_progress_while_running(make):
    duo = make(live_view=True, watch_max_seconds=20_000)
    duo.gate.clear()
    duo.submit("k1")
    deadline = time.monotonic() + 10
    while not [p for p in duo.progress if p[1] == "read"] and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ("k1", "read", 0.0) in duo.progress
    deadline = time.monotonic() + 10  # the watch is opened just after the first report
    while duo.outbox.get("k1").watch_task is None:
        assert time.monotonic() < deadline, "the sender never opened a watch"
        time.sleep(0.02)
    duo.gate.set()
    row = duo.wait_outbox("k1", "DONE")
    assert row.result == 1 and row.watch_task is None
    assert duo.wait_finals(1) == [("k1", "DONE", 1)]


@pytest.mark.slow
def test_bystander_does_not_kill_watch_or_job(make):
    """Canary B5 through Outlast: with the heartbeat keeper, the read-only CLI leaves the
    live view alone, and the job is recorded once."""
    duo = make(speed=1, live_view=True, stale=3, heartbeat_interval=0.5, step_seconds=12.0)
    duo.submit("k1")
    watch = open_watch_older_than_stale_limit(duo)
    assert watch.state == "RUNNING" and watch.current_step == "read"
    bystander = a2actl_agents_list(duo.tmp_path / "a2a.db", stale=3)
    assert bystander.returncode == 0, bystander.stdout + bystander.stderr
    assert duo.client.watch_poll(watch.task_id).failed is False
    assert [j.task_id for j in duo.a2a_open_jobs()] == [watch.task_id]
    row = duo.wait_outbox("k1", "DONE", timeout=20)
    assert row.result == 1 and duo.bench.ledger() == [("k1", "12 birds die")]
    assert duo.client.watch_poll(watch.task_id).done


@pytest.mark.slow
def test_watch_killed_by_bystander_falls_back_to_status_poll(make):
    """With the keeper off, the bystander fails the A2A watch job exactly as in canary B5.
    The work is untouched: status polling carries the job to DONE."""
    duo = make(speed=1, live_view=True, stale=3, heartbeat_interval=10_000, step_seconds=12.0)
    duo.submit("k1")
    watch = open_watch_older_than_stale_limit(duo)
    bystander = a2actl_agents_list(duo.tmp_path / "a2a.db", stale=3)
    assert bystander.returncode == 0, bystander.stdout + bystander.stderr
    assert duo.client.watch_poll(watch.task_id).failed is True
    row = duo.wait_outbox("k1", "DONE", timeout=25)
    assert row.result == 1 and duo.bench.ledger() == [("k1", "12 birds die")]
    assert duo.wait_finals(1) == [("k1", "DONE", 1)]


def test_open_watches_bounded_by_pool(make):
    duo = make(live_view=True, pool_size=2, watch_max_seconds=20_000, step_seconds=0.05)
    # A watch is opened when the sender sees a job RUNNING. A step of 0.05 s can be over
    # between two looks on a busy machine, so the first jobs are held in their step until
    # a watch is open; the rest run freely while the peak is sampled.
    duo.gate.clear()
    for i in range(20):
        duo.submit(f"k{i}", text=f"report {i}")

    def running_watches() -> int:
        return len([j for j in duo.a2a_open_jobs() if j.state == "RUNNING"])

    deadline = time.monotonic() + 30
    peak = 0
    while peak == 0:
        assert time.monotonic() < deadline, "the sender never opened a watch"
        peak = running_watches()
        time.sleep(0.005)
    duo.gate.set()
    while time.monotonic() < deadline:
        peak = max(peak, running_watches())
        if all((row := duo.outbox.get(f"k{i}")) and row.state == "DONE" for i in range(20)):
            break
        time.sleep(0.005)
    assert all(duo.outbox.get(f"k{i}").state == "DONE" for i in range(20))
    assert 1 <= peak <= 4, f"peak open A2A watch jobs: {peak}"  # 2 x pool, far below A2A's 8 threads
    assert len(duo.bench.ledger()) == 20


def test_results_identical_with_view_off(make):
    outcomes = {}
    for view in (True, False):
        duo = make(live_view=view, watch_max_seconds=20_000)
        for i in range(6):
            duo.submit(f"k{i}", text=f"report {i}")
        rows = [duo.wait_outbox(f"k{i}", "DONE") for i in range(6)]
        outcomes[view] = ([(r.job_key, r.state, r.result) for r in rows], sorted(duo.bench.ledger()),
                          duo.wait_finals(6))
        assert all(r.watch_task is None for r in rows)
    assert outcomes[True] == outcomes[False]
