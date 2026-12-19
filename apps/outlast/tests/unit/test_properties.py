"""Property test: under random submissions, failures, worker losses, cancels and decisions,
the ledger effect of a job is applied at most once at every moment, and exactly once for
every job that finishes."""

from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from outlast.errors import Transient
from outlast.store import FINAL, STATES
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

KEYS = ["j0", "j1", "j2", "j3"]
keys = st.sampled_from(KEYS)
operations = st.lists(
    st.one_of(
        st.tuples(st.just("submit"), keys, st.integers(0, 1), st.booleans()),
        st.tuples(st.just("fail"), keys, st.sampled_from(["read", "commit_before", "commit_after"])),
        st.tuples(st.just("lose_worker")),
        st.tuples(st.just("cancel"), keys),
        st.tuples(st.just("decide"), keys, st.booleans()),
        st.tuples(st.just("pause"), st.integers(1, 4)),
    ),
    min_size=1,
    max_size=30,
)


def rows_per_key(bench: Bench) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for job_key, note in bench.ledger():
        found.setdefault(job_key, []).append(note)
    return found


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(operations)
def test_effect_at_most_once_and_exactly_once_after_faults_stop(ops):
    with tempfile.TemporaryDirectory() as folder:
        bench = Bench(Path(folder))
        failures: dict[tuple[str, str], int] = {}
        lock = threading.Lock()

        def injected(job_key: str, where: str) -> bool:
            with lock:
                left = failures.get((job_key, where), 0)
                if left:
                    failures[(job_key, where)] = left - 1
                return bool(left)

        @workflow("prop", registry=bench.registry)
        class Flow:
            @step(kind="model")
            def read(ctx):
                if injected(ctx.job_key, "read"):
                    raise Transient("provider 502")
                return {"variant": ctx.input["variant"]}

            @step
            def approve(ctx):
                if ctx.input["needs_approval"]:
                    ctx.wait_for_approval("d", {"variant": ctx.input["variant"]})
                return {}

            @step
            def commit(ctx):
                if injected(ctx.job_key, "commit_before"):
                    raise Transient("before the effect")
                ctx.effect(
                    f"ledger:{ctx.job_key}",
                    lambda conn: conn.execute(
                        "INSERT INTO ledger (job_key, note) VALUES (?, ?)",
                        (ctx.job_key, str(ctx.outputs["read"]["variant"])),
                    ).rowcount,
                )
                if injected(ctx.job_key, "commit_after"):
                    raise Transient("after the effect, before the commit")
                return {"ok": True}

        first_input: dict[str, int] = {}
        try:
            bench.start()
            for op in ops:
                if op[0] == "submit":
                    _, key, variant, needs_approval = op
                    result = bench.submit(key, method="prop", variant=variant, needs_approval=needs_approval)
                    if result.created:
                        first_input[key] = variant
                elif op[0] == "fail":
                    with lock:
                        failures[(op[1], op[2])] = min(failures.get((op[1], op[2]), 0) + 1, 2)
                elif op[0] == "lose_worker":
                    bench.stop(grace_seconds=0.0)  # running steps are abandoned mid-flight
                    bench.start()
                elif op[0] == "cancel" and op[1] in first_input:
                    bench.store.cancel(op[1])
                elif op[0] == "decide":
                    for approval in bench.store.pending_approvals():
                        if approval.job_key == op[1]:
                            bench.store.decide(approval.approval_id, op[2], "owner")
                elif op[0] == "pause":
                    time.sleep(op[1] / 1000)
                assert all(len(notes) <= 1 for notes in rows_per_key(bench).values())

            # Faults stop. An operator approves what is waiting and requeues what is dead.
            deadline = time.monotonic() + 20
            while True:
                for approval in bench.store.pending_approvals():
                    bench.store.decide(approval.approval_id, True, "owner")
                jobs = {key: bench.store.get(key) for key in first_input}
                for key, job in jobs.items():
                    if job.state == "DEAD":
                        bench.store.requeue(key)
                if all(job.state in FINAL for job in jobs.values()):
                    break
                assert time.monotonic() < deadline, {k: (j.state, j.error) for k, j in jobs.items()}
                time.sleep(0.005)

            ledger = rows_per_key(bench)
            for key, job in jobs.items():
                assert job.state in STATES
                if job.state == "DONE":
                    assert ledger.get(key) == [str(first_input[key])], (key, ledger.get(key))
                    kinds = [e.kind for e in bench.store.events(job_key=key)]
                    assert kinds.count("done") == 1 and kinds.count("effect_applied") == 1
                else:
                    assert key not in ledger, (key, job.state, ledger[key])
            assert set(ledger) <= set(first_input)
        finally:
            bench.close()
