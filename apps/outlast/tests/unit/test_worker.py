from __future__ import annotations

import threading
import time

import pytest

from outlast.errors import Reject, Transient, WorkerAlreadyRunning
from outlast.worker import Worker
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


def test_runs_steps_in_order_and_stores_result(bench):
    order = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            order.append("a")
            return 1

        @step
        def b(ctx):
            order.append("b")
            return 2

        @step
        def c(ctx):
            order.append("c")
            return {"sum": ctx.outputs["a"] + ctx.outputs["b"]}

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DONE")
    assert order == ["a", "b", "c"] and job.result == {"sum": 3} and job.cursor == 3
    assert [s.state for s in bench.store.steps("k1")] == ["DONE", "DONE", "DONE"]


def test_committed_step_not_rerun_after_restart(bench):
    calls = {"a": 0, "b": 0}
    gate = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            calls["a"] += 1
            return "from-a"

        @step
        def b(ctx):
            calls["b"] += 1
            if not gate.is_set():
                time.sleep(30)  # the first worker is abandoned mid-step
            return ctx.outputs["a"]

    bench.start()
    bench.submit()
    while calls["b"] == 0:
        time.sleep(0.005)
    bench.stop(grace_seconds=0.05)  # step b still running: its worker is gone
    gate.set()
    bench.start()
    job = bench.wait("k1", "DONE")
    assert job.result == "from-a" and calls == {"a": 1, "b": 2}
    assert bench.store.steps("k1")[1].attempts == 2


def test_transient_retries_then_succeeds(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            if ctx.attempt < 3:
                raise Transient("provider 502")
            return {"attempt": ctx.attempt}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"attempt": 3}
    kinds = [e.kind for e in bench.store.events(job_key="k1")]
    assert kinds.count("step_failed") == 2 and kinds.count("claimed") == 3


def test_exhausted_dead(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=2)
        def read(ctx):
            raise Transient("provider down")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "Transient" and bench.store.steps("k1")[0].attempts == 2


def test_exhausted_skip_continues_with_marker(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=2, on_exhausted="skip")
        def second_read(ctx):
            raise Transient("provider down")

        @step
        def compare(ctx):
            return {"second": ctx.outputs["second_read"]}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"second": {"skipped": True}}
    first = bench.store.steps("k1")[0]
    assert first.state == "SKIPPED" and first.attempts == 2 and first.last_error["type"] == "Transient"


def test_five_other_failures_go_dead_even_with_attempts_left(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=60, on_exhausted="skip")
        def buggy(ctx):
            raise KeyError("a bug, not the weather")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    row = bench.store.steps("k1")[0]
    assert (row.attempts, row.other_failures) == (5, 5) and job.error["type"] == "KeyError"


def test_reject_is_final(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def validate(ctx):
            raise Reject("pen 9 does not exist")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "REJECTED")
    assert job.error["reason"] == "pen 9 does not exist"
    assert bench.store.steps("k1")[0].attempts == 1


def test_park_uses_no_attempt_and_resumes_on_approve(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=1)
        def approve(ctx):
            ctx.wait_for_approval("d1", {"ask": "ok?"})
            return {"went": "through"}

    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    assert bench.store.steps("k1")[0].attempts == 0
    time.sleep(0.05)
    assert bench.store.get("k1").state == "WAITING_APPROVAL"  # stays parked; nothing times out
    bench.store.decide("k1#d1", True, "owner")
    assert bench.wait("k1", "DONE").result == {"went": "through"}
    assert bench.store.steps("k1")[0].attempts == 1


def test_deny_rejects(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def approve(ctx):
            ctx.wait_for_approval("d1", {"ask": "ok?"})
            return {"went": "through"}

    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    bench.store.decide("k1#d1", False, "owner")
    assert bench.wait("k1", "REJECTED").error["reason"] == "denied"


def test_cancel_during_step_discards_output_and_local_effect(bench):
    entered, leave = threading.Event(), threading.Event()
    step_threads = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            step_threads.append(threading.current_thread())
            entered.set()
            leave.wait(5)
            ctx.effect("e1", lambda conn: conn.execute("INSERT INTO ledger (job_key, note) VALUES ('k1', 'x')").rowcount)
            return {"written": True}

    bench.start()
    bench.submit()
    assert entered.wait(5)
    bench.store.cancel("k1")
    leave.set()
    step_threads[0].join(5)  # the step has written its effect, tried to commit, and been refused
    assert not step_threads[0].is_alive()
    job = bench.store.get("k1")
    assert job.state == "CANCELLED" and job.result is None
    assert bench.ledger() == []


def test_unknown_method_dead_then_requeue_runs(bench):
    bench.start()
    bench.submit(method="ledger.ingest")
    job = bench.wait("k1", "DEAD")
    assert job.error == {"type": "UnknownMethod", "message": "no workflow registered for method 'ledger.ingest'"}

    @workflow("ledger.ingest", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            return {"read": ctx.input["text"]}

    bench.store.requeue("k1")
    assert bench.wait("k1", "DONE").result == {"read": "hello"}


def test_second_worker_refused_and_lock_released_on_stop(bench):
    bench.start()
    with pytest.raises(WorkerAlreadyRunning):
        Worker(bench.store, bench.registry).start()
    bench.stop()
    other = Worker(bench.store, bench.registry, poll_interval=0.01)
    other.start()
    other.stop()


def test_foreign_lease_requeued_on_start(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=3)
        def read(ctx):
            return {"attempt": ctx.attempt}

    bench.submit()
    bench.store.claim_due("a-dead-worker", 1, 60)
    bench.store.step_begin("k1", "a-dead-worker", 0, "read")
    bench.start()
    assert bench.wait("k1", "DONE").result == {"attempt": 2}
    assert "lease_voided" in [e.kind for e in bench.store.events(job_key="k1")]


def test_lost_worker_on_last_attempt_applies_exhaustion_rule(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=1)
        def read(ctx):
            return {"never": "runs again"}

    bench.submit()
    bench.store.claim_due("a-dead-worker", 1, 60)
    bench.store.step_begin("k1", "a-dead-worker", 0, "read")
    bench.start()
    assert bench.wait("k1", "DEAD").error["type"] == "WorkerLost"


def test_pool_runs_two_jobs_at_once_not_three(bench):
    running, peak, release = [0], [0], threading.Event()
    lock = threading.Lock()
    two_running = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def work(ctx):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
                if running[0] == 2:
                    two_running.set()
            release.wait(5)
            with lock:
                running[0] -= 1
            return {}

    bench.start()
    for i in range(5):
        bench.submit(f"k{i}")
    assert two_running.wait(5)  # the pool fills; the last assertion shows it never held a third
    release.set()
    for i in range(5):
        bench.wait(f"k{i}", "DONE")
    assert peak[0] == 2


def test_job_with_far_future_due_time_still_runs(bench):
    """A wall clock that jumped backwards must not strand a job behind a due time that
    no backoff could have produced."""
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            if ctx.attempt == 1:
                raise Transient("once")
            return {"ok": True}

    bench.submit()
    bench.store.claim_due("w0", 1, 60)
    bench.store.step_begin("k1", "w0", 0, "read")
    bench.store.step_failed("k1", "w0", 0, kind="transient", error={"type": "Transient"},
                            to_state="RETRY_WAIT", next_run_at=bench.clock.now() + 10_000_000)
    bench.start()
    assert bench.wait("k1", "DONE").result == {"ok": True}


def test_stop_between_steps_releases_the_job(bench):
    reached = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            reached.set()
            time.sleep(0.15)
            return 1

        @step
        def b(ctx):
            return 2

    bench.start()
    bench.submit()
    reached.wait(5)
    bench.stop(grace_seconds=2.0)
    job = bench.store.get("k1")
    assert job.state == "RETRY_WAIT" and job.cursor == 1 and job.lease_owner is None
    bench.start()
    assert bench.wait("k1", "DONE").result == 2


def test_backoff_due_while_stopped_runs_on_start(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            return {"attempt": ctx.attempt}

    bench.submit()
    bench.store.claim_due("w0", 1, 60)
    bench.store.step_begin("k1", "w0", 0, "read")
    bench.store.step_failed("k1", "w0", 0, kind="transient", error={"type": "Transient"},
                            to_state="RETRY_WAIT", next_run_at=bench.clock.now() - 100)
    bench.start()
    assert bench.wait("k1", "DONE", timeout=2).result == {"attempt": 2}


def test_closing_the_store_under_a_running_worker_is_quiet_and_loses_nothing(tmp_path, caplog):
    """Shutdown order goes wrong in real programs. Closing the store while a step is running
    must not crash, must not log errors for ever, and the job must finish after a restart."""
    import logging
    import threading

    from outlast.store import JobStore
    from outlast.worker import Worker

    bench = Bench(tmp_path)
    started, release = threading.Event(), threading.Event()
    mine: list[threading.Thread] = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def slow(ctx):
            mine.append(threading.current_thread())
            started.set()
            release.wait(5)
            return {"ok": True}

    bench.submit("k1")
    worker = bench.start()
    assert started.wait(5)
    with caplog.at_level(logging.WARNING, logger="outlast"):
        bench.store.close()  # the wrong order: the worker is still running
        release.set()
        mine[0].join(5)  # the job thread meets the closed store and ends
        assert not mine[0].is_alive()
        time.sleep(0.1)  # a few loop ticks against the closed store
        worker.stop(0.5)
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []

    again = JobStore(bench.path, clock=bench.clock)
    second = Worker(again, bench.registry, poll_interval=0.01, seed=1)
    second.start()
    deadline = time.monotonic() + 8
    while again.get("k1").state != "DONE":
        assert time.monotonic() < deadline, again.get("k1")
        time.sleep(0.01)
    second.stop(0.5)
    again.close()


# ---- a second thread on the same job -------------------------------------------------------

def slow_first_call_flow(bench):
    """a (blocks on its first call), b, c (blocks until released)."""
    calls = {"a": 0, "b": 0, "c": 0}
    box = {"threads": [], "peak": 0, "now": 0}
    first_in, let_first_go, c_in, let_c_go = (threading.Event() for _ in range(4))
    lock = threading.Lock()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def a(ctx):
            with lock:
                calls["a"] += 1
                mine = calls["a"]
                box["now"] += 1
                box["peak"] = max(box["peak"], box["now"])
            try:
                if mine == 1:
                    box["threads"].append(threading.current_thread())
                    first_in.set()
                    let_first_go.wait(10)
                    return "from the abandoned thread"
                return "from the second thread"
            finally:
                with lock:
                    box["now"] -= 1

        @step(kind="model")
        def b(ctx):
            calls["b"] += 1
            return f"b saw a {ctx.outputs['a']}"

        @step
        def c(ctx):
            calls["c"] += 1
            c_in.set()
            let_c_go.wait(10)
            return "done"

    return calls, box, first_in, let_first_go, c_in, let_c_go


def test_a_step_abandoned_by_stop_cannot_commit_once_the_worker_has_started_again(bench):
    calls, box, first_in, let_first_go, c_in, let_c_go = slow_first_call_flow(bench)
    worker = bench.start()
    bench.submit()
    assert first_in.wait(5)
    worker.stop(grace_seconds=0.05)  # the model call outlives the grace period
    worker.start()                   # the same object again
    assert c_in.wait(5)              # a second thread has run a and b and is inside c
    let_first_go.set()               # now the abandoned call returns and tries to commit step a
    box["threads"][0].join(5)
    assert bench.store.steps("k1")[0].output == "from the second thread"
    assert bench.store.get("k1").cursor == 2
    let_c_go.set()
    assert bench.wait("k1", "DONE").result == "done"
    assert calls == {"a": 2, "b": 1, "c": 1}
    assert bench.store.steps("k1")[1].output == "b saw a from the second thread"
    assert [e.kind for e in bench.store.events(job_key="k1")].count("step_done") == 3


def test_a_job_requeued_while_its_step_still_runs_is_never_run_by_two_threads(bench):
    calls, box, first_in, let_first_go, c_in, let_c_go = slow_first_call_flow(bench)
    let_c_go.set()
    bench.start()
    bench.submit()
    assert first_in.wait(5)
    bench.store.mark_dead("k1", {"type": "OperatorStopped"})
    bench.store.requeue("k1")        # an operator stops and requeues it; the model call is still out
    bench.worker.wake()
    time.sleep(0.2)
    assert calls["a"] == 1           # it waits for the thread that still has it
    let_first_go.set()
    assert bench.wait("k1", "DONE").result == "done"
    assert calls == {"a": 2, "b": 1, "c": 1} and box["peak"] == 1
    assert bench.store.steps("k1")[0].output == "from the second thread"


# ---- a workflow that changed under a stored job ---------------------------------------------

def three_step_flow(registry, names=("read", "approve", "commit")):
    def make(name):
        def body(ctx):
            if name == "approve":
                ctx.wait_for_approval("d", {"ask": "ok?"})
            return name
        body.__name__ = name
        return step(body)

    return workflow("wf", registry=registry)(type("Flow", (), {name: make(name) for name in names}))


def test_a_job_whose_workflow_lost_the_step_it_was_at_goes_dead_with_a_reason(bench):
    from outlast.workflow import Registry

    old = bench.registry
    three_step_flow(old)
    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    bench.stop()

    bench.registry = Registry()      # the office was redeployed with a shorter workflow
    three_step_flow(bench.registry, names=("read",))
    bench.start()
    bench.store.decide("k1#d", True, "owner")
    bench.worker.wake()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "WorkflowChanged"
    assert "step 2" in job.error["message"] and "1 step" in job.error["message"]
    assert [e.kind for e in bench.store.events(job_key="k1")].count("claimed") == 2  # no spinning
    bench.stop()

    bench.registry = old             # the old workflow is registered again and the job requeued
    bench.start()
    bench.store.requeue("k1")
    bench.worker.wake()
    assert bench.wait("k1", "DONE").result == "commit"


def test_a_step_recorded_under_another_name_is_a_changed_workflow(bench):
    from outlast.workflow import Registry

    three_step_flow(bench.registry)
    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    bench.stop()
    bench.registry = Registry()      # same length, but the first step is now something else
    three_step_flow(bench.registry, names=("parse", "approve", "commit"))
    bench.start()
    bench.store.decide("k1#d", True, "owner")
    bench.worker.wake()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "WorkflowChanged"
    assert "'read'" in job.error["message"] and "'parse'" in job.error["message"]


def test_steps_added_after_the_one_a_job_is_at_do_not_stop_it(bench):
    from outlast.workflow import Registry

    three_step_flow(bench.registry)
    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    bench.stop()
    bench.registry = Registry()
    three_step_flow(bench.registry, names=("read", "approve", "commit", "notify"))
    bench.start()
    bench.store.decide("k1#d", True, "owner")
    bench.worker.wake()
    assert bench.wait("k1", "DONE").result == "notify"


# ---- failures outside the ordinary path -----------------------------------------------------

def test_an_internal_error_is_retried_with_backoff_a_few_times_and_then_the_job_rests(bench, monkeypatch):
    seen = []

    def broken(job_key, seq):
        seen.append(job_key)
        raise RuntimeError("a bug in the store")

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def only(ctx):
            return 1

    monkeypatch.setattr(bench.store, "step", broken)
    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "InternalError" and "a bug in the store" in job.error["message"]
    assert len(seen) == 5
    kinds = [e.kind for e in bench.store.events(job_key="k1")]
    assert kinds.count("deferred") == 4 and kinds.count("claimed") == 5


def test_a_step_that_raises_a_base_exception_fails_like_any_other_error(bench):
    import asyncio

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")  # 60 attempts for passing trouble; this is not passing trouble
        def read(ctx):
            raise asyncio.CancelledError()

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "CancelledError"
    assert bench.store.steps("k1")[0].attempts == 5  # the limit for errors that are not the provider's


def test_system_exit_after_a_local_effect_releases_the_store_and_the_job_carries_on(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            ctx.effect("ledger", lambda conn: conn.execute(
                "INSERT INTO ledger (job_key, note) VALUES (?, 'sale')", (ctx.job_key,)).rowcount)
            if ctx.attempt == 1:
                raise SystemExit(1)
            return {"ok": True}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"ok": True}
    assert bench.ledger() == [("k1", "sale")]  # the first attempt's write was rolled back, not left pending
    failures = [e for e in bench.store.events(job_key="k1") if e.kind == "step_failed"]
    assert [e.data["error_type"] for e in failures] == ["SystemExit"]  # recorded, not a thread that vanished
