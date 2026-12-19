"""Steps that run a real OpenMinion Agent turn (against the offline stub)."""

from __future__ import annotations

import json
import time

import pytest
from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError
from pydantic import BaseModel

from outlast.agent_turn import extract_json
from outlast.errors import classify
from outlast.testing.stub_model import StubReply
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench


class Echo(BaseModel):
    word: str


@pytest.fixture
def bench(tmp_path, stub):
    b = Bench(tmp_path)
    yield b
    b.close()


def typed_agent():
    return Agent(instructions='Return JSON like {"word": "..."}.', output_type=Echo,
                 session_id=f"typed-{time.time_ns()}")


def fallback_agent():
    return Agent(instructions='FALLBACK-PROMPT Reply with only this JSON: {"word": "..."}',
                 session_id=f"fallback-{time.time_ns()}")


def test_real_errors_classify():
    """Pins outlast.errors.classify against the real OpenMinion classes."""
    assert classify(ProviderError("502")) == "transient"
    assert classify(TurnTimeoutError("90 s")) == "transient"
    assert classify(AgentOutputValidationError.__new__(AgentOutputValidationError)) == "validation"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ('{"word": "hi"}', {"word": "hi"}),
        ('openminion: {"word": "hi"}', {"word": "hi"}),
        ('Sure! {"a": {"b": [1, 2]}} hope that helps {"later": 1}', {"a": {"b": [1, 2]}}),
        ('```json\n[1, 2]\n```', [1, 2]),
    ],
)
def test_extract_json_finds_the_first_json_value(text, value):
    assert extract_json(text) == value


def test_extract_json_raises_when_there_is_none():
    with pytest.raises(ValueError):
        extract_json("no braces here")


def test_turn_ok_records_ids_and_event(bench, stub):
    stub.script = lambda body: StubReply(content='{"word": "hi"}')

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            turn = ctx.agent_turn(typed_agent, "12 birds die for pen 3", timeout_seconds=60)
            return {"word": turn.output.word, "fallback": turn.used_fallback}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE", timeout=30).result == {"word": "hi", "fallback": False}
    row = bench.store.steps("k1")[0]
    assert row.session_id and row.run_id and row.thread_id
    [event] = [e for e in bench.store.events(job_key="k1") if e.kind == "agent_turn"]
    assert event.data["ok"] is True and event.data["used_fallback"] is False
    assert event.data["seconds"] > 0 and event.data["run_id"] == row.run_id
    assert "birds" not in json.dumps(event.data)


@pytest.mark.slow
def test_provider_502_retries_then_done(bench, stub):
    stub.script = lambda body: StubReply(status=502, content="bad gateway")

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            if ctx.attempt == 3:
                stub.script = lambda body: StubReply(content='{"word": "back"}')
            return ctx.agent_turn(typed_agent, "say hi", timeout_seconds=60).output

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE", timeout=60).result == {"word": "back"}
    assert bench.store.steps("k1")[0].attempts == 3
    turns = [e.data for e in bench.store.events(job_key="k1") if e.kind == "agent_turn"]
    assert [t["ok"] for t in turns] == [False, False, True]
    assert turns[0]["error_type"] == "ProviderError"


def test_third_validation_failure_uses_fallback(bench, stub):
    def script(body):
        if "FALLBACK-PROMPT" in json.dumps(body.get("messages")):
            return StubReply(content='Here you go: {"word": "plain"}')
        return StubReply(content="I would rather chat than return JSON")

    stub.script = script

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            turn = ctx.agent_turn(
                typed_agent, "say hi", timeout_seconds=60,
                fallback_factory=fallback_agent,
                parse_fallback=lambda text: Echo.model_validate(extract_json(text)),
            )
            return {"word": turn.output.word, "fallback": turn.used_fallback}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE", timeout=60).result == {"word": "plain", "fallback": True}
    row = bench.store.steps("k1")[0]
    assert (row.attempts, row.validation_failures) == (3, 2)


def test_a_reply_refused_for_its_shape_is_read_by_the_lenient_reader_in_the_same_attempt(bench, stub):
    """What oss-20b did on Cortensor's Portal: the arguments of OpenMinion's respond call,
    written as the visible reply. The typed agent refuses it; the answer is inside."""
    stub.script = lambda body: StubReply(content='{"answer": "{\\"word\\": \\"hi\\"}", "freshness": "none"}')

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            turn = ctx.agent_turn(
                typed_agent, "say hi", timeout_seconds=60,
                fallback_factory=fallback_agent,
                parse_fallback=lambda text: Echo.model_validate(extract_json(text)),
            )
            return {"word": turn.output.word, "fallback": turn.used_fallback, "text": turn.text}

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DONE", timeout=30)
    assert job.result["word"] == "hi" and job.result["fallback"] is True
    assert job.result["text"].endswith('"freshness": "none"}')  # the reply as it came
    row = bench.store.steps("k1")[0]
    assert (row.attempts, row.validation_failures) == (1, 0)
    [event] = [e for e in bench.store.events(job_key="k1") if e.kind == "agent_turn"]
    assert event.data["ok"] is True and event.data["used_fallback"] is True


def test_a_refused_reply_is_left_refused_when_no_reader_was_given(bench, stub):
    stub.script = lambda body: StubReply(content='{"answer": "{\\"word\\": \\"hi\\"}", "freshness": "none"}')

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model", max_attempts=1)
        def read(ctx):
            return ctx.agent_turn(typed_agent, "say hi", timeout_seconds=60).output

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD", timeout=30)
    assert job.error["type"] == "AgentOutputValidationError"


def test_fallback_that_cannot_be_parsed_counts_as_a_validation_failure(bench, stub):
    stub.script = lambda body: StubReply(content="never any JSON")

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model", max_attempts=4)
        def read(ctx):
            return ctx.agent_turn(typed_agent, "say hi", timeout_seconds=60,
                                  fallback_factory=fallback_agent).output

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD", timeout=60)
    row = bench.store.steps("k1")[0]
    assert (row.attempts, row.validation_failures, row.other_failures) == (4, 4, 0)
    assert job.error["type"] == "OutputInvalid"
