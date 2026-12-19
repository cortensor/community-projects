from __future__ import annotations

import datetime

import pytest
from pydantic import BaseModel

from outlast.errors import Transient
from outlast.workflow import Registry, check_event_data, step, workflow
from tests.unit.helpers import Bench


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


def test_steps_register_in_definition_order_with_default_budgets():
    registry = Registry()

    @workflow("ledger.ingest", registry=registry)
    class Ingest:
        @step(kind="model")
        def read(ctx): ...

        @step
        def validate(ctx): ...

        @step(max_attempts=8, on_exhausted="skip", kind="model")
        def second_read(ctx): ...

        def helper(self): ...

    spec = registry.get("ledger.ingest")
    assert [s.name for s in spec.steps] == ["read", "validate", "second_read"]
    assert [s.max_attempts for s in spec.steps] == [60, 5, 8]
    assert [s.on_exhausted for s in spec.steps] == ["dead", "dead", "skip"]
    assert registry.get("nope") is None


def test_duplicate_workflow_name_and_empty_workflow_are_refused():
    registry = Registry()

    @workflow("a", registry=registry)
    class A:
        @step
        def one(ctx): ...

    with pytest.raises(ValueError, match="already registered"):
        @workflow("a", registry=registry)
        class B:
            @step
            def one(ctx): ...

    with pytest.raises(ValueError, match="no steps"):
        @workflow("empty", registry=registry)
        class C:
            pass


def test_bad_step_options_are_refused():
    with pytest.raises(ValueError):
        step(on_exhausted="explode")
    with pytest.raises(ValueError):
        step(max_attempts=0)


def test_event_data_must_be_short_scalars():
    check_event_data({"n": 1, "ok": True, "x": None, "ms": 1.5, "name": "read"})
    with pytest.raises(ValueError):
        check_event_data({"text": "a" * 121})
    with pytest.raises(ValueError):
        check_event_data({"blob": {"nested": 1}})


def test_outputs_of_earlier_steps_are_visible_and_read_only(bench):
    seen = {}

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def first(ctx):
            return {"n": 1}

        @step
        def second(ctx):
            seen["outputs"] = dict(ctx.outputs)
            seen["input"] = ctx.input
            with pytest.raises(TypeError):
                ctx.outputs["first"] = "tampered"
            return {"n": ctx.outputs["first"]["n"] + 1}

    bench.start()
    bench.submit(text="hi")
    assert bench.wait("k1", "DONE").result == {"n": 2}
    assert seen == {"outputs": {"first": {"n": 1}}, "input": {"text": "hi"}}


class Draft(BaseModel):
    pen: int
    when: datetime.date


def test_output_pydantic_is_dumped(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            return {"draft": Draft(pen=3, when=datetime.date(2026, 12, 18)), "all": [Draft(pen=1, when=datetime.date(2026, 1, 1))]}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {
        "draft": {"pen": 3, "when": "2026-12-18"},
        "all": [{"pen": 1, "when": "2026-01-01"}],
    }


def test_output_datetime_fails_with_step_name_and_worker_survives(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def bad(ctx):
            return {"when": datetime.datetime(2026, 12, 18), "tags": {1, 2}}

    @workflow("fine", registry=bench.registry)
    class Fine:
        @step
        def ok(ctx):
            return {"ok": True}

    bench.start()
    bench.submit("k1")
    job = bench.wait("k1", "DEAD")
    assert "step 'bad'" in job.error["message"]
    bench.submit("k2", method="fine")
    assert bench.wait("k2", "DONE").result == {"ok": True}


def test_local_effect_runs_once_and_returns_receipt(bench):
    calls = []

    def write(conn, key):
        calls.append(key)
        conn.execute("INSERT INTO ledger (job_key, note) VALUES (?, 'sale')", (key,))
        return {"rows": 1}

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            return ctx.effect(f"ledger:{ctx.job_key}", lambda conn: write(conn, ctx.job_key))

        @step
        def again(ctx):
            return ctx.effect(f"ledger:{ctx.job_key}", lambda conn: write(conn, ctx.job_key))

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"rows": 1}
    assert calls == ["k1"] and bench.ledger() == [("k1", "sale")]


def test_local_effect_rolls_back_when_step_raises_after_it(bench):
    attempts = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            attempts.append(ctx.attempt)
            ctx.effect("e1", lambda conn: conn.execute("INSERT INTO ledger (job_key, note) VALUES (?, 'x')", (ctx.job_key,)).rowcount)
            if ctx.attempt == 1:
                assert len(bench.ledger()) == 1  # visible inside the open transaction
                raise Transient("fails after the effect")
            return {"ok": True}

    bench.start()
    bench.submit()
    bench.wait("k1", "DONE")
    assert attempts == [1, 2]
    assert bench.ledger() == [("k1", "x")]  # the first attempt's row was rolled back


def test_external_effect_receipt_survives_step_failure(bench):
    sent = []

    def send(effect_key):
        sent.append(effect_key)
        return {"message_id": 42}

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def notify(ctx):
            receipt = ctx.effect(f"tg:{ctx.job_key}", send, external=True)
            if ctx.attempt == 1:
                raise Transient("died after sending")
            return receipt

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"message_id": 42}
    assert sent == ["tg:k1"]


def test_wait_for_approval_parks_then_returns_after_approve(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def approve(ctx):
            ctx.wait_for_approval("digest-1", {"ask": "record 500 dead birds?"})
            return {"approved": True}

    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    [approval] = bench.store.pending_approvals()
    assert approval.prompt == {"ask": "record 500 dead birds?"}
    bench.store.decide(approval.approval_id, True, "owner")
    assert bench.wait("k1", "DONE").result == {"approved": True}


INSERT_SALE = "INSERT INTO ledger (job_key, note) VALUES (?, 'sale')"


def test_two_jobs_using_the_same_effect_key_each_apply_their_own_effect(bench):
    """An effect key names an effect within its job. A key that does not mention the job
    (the natural way to write it) must not hand one job another job's receipt."""

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            return ctx.effect("commit", lambda conn: {
                "for": ctx.job_key, "rows": conn.execute(INSERT_SALE, (ctx.job_key,)).rowcount})

    bench.start()
    bench.submit("k1")
    bench.submit("k2")
    assert bench.wait("k1", "DONE").result == {"for": "k1", "rows": 1}
    assert bench.wait("k2", "DONE").result == {"for": "k2", "rows": 1}
    assert sorted(bench.ledger()) == [("k1", "sale"), ("k2", "sale")]


@pytest.mark.parametrize("how", ["with", "commit", "sql", "rollback"])
def test_an_effect_that_tries_to_end_the_transaction_is_stopped_before_anything_is_written(bench, how):
    def write(conn, job_key):
        if how == "with":
            with conn:  # commits on the way out
                conn.execute(INSERT_SALE, (job_key,))
        else:
            conn.execute(INSERT_SALE, (job_key,))
            {"commit": conn.commit, "rollback": conn.rollback, "sql": lambda: conn.execute("COMMIT")}[how]()
        return {"ok": True}

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            return ctx.effect("ledger", lambda conn: write(conn, ctx.job_key))

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "EffectMisuse" and "must not commit" in job.error["message"]
    assert bench.ledger() == []  # nothing reached the ledger
    assert bench.store.steps("k1")[0].attempts == 1  # and no retry could write it a second time
    bench.submit("k2", method="wf")  # the connection is usable again: the next job is judged the same way
    assert bench.wait("k2", "DEAD").error["type"] == "EffectMisuse"


def test_an_effect_that_ends_the_transaction_anyway_is_never_run_again(bench):
    """The backstop: if the transaction is gone after fn, the write may be in the ledger with
    no receipt. Running fn again would write it twice, so the job stops for a person."""

    def write(conn, job_key):
        conn.execute(INSERT_SALE, (job_key,))
        conn.set_authorizer(None)  # going out of its way
        conn.commit()
        raise Transient("and then a failure that would normally be retried")

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            return ctx.effect("ledger", lambda conn: write(conn, ctx.job_key))

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "EffectMisuse" and "may already be applied" in job.error["message"]
    assert bench.ledger() == [("k1", "sale")] and bench.store.steps("k1")[0].attempts == 1


def test_a_model_call_cannot_follow_a_local_effect_in_the_same_step(bench):
    """The store's write lock is held from a local effect until the step commits. A model call
    there would block every submit and status request for as long as the call takes."""

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            ctx.effect("ledger", lambda conn: conn.execute(INSERT_SALE, (ctx.job_key,)).rowcount)
            return ctx.agent_turn(lambda: None, "summarise it")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "EffectMisuse" and "after a local effect" in job.error["message"]
    assert bench.ledger() == [] and bench.store.steps("k1")[0].attempts == 1
