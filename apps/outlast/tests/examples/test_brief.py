"""The five turns of a brief, run as a plain script and as an Outlast job, against a stub
model that answers each turn properly unless a test makes it fail."""

from __future__ import annotations

import json
import time

import pytest
from openminion import Agent

from examples.long_brief.brief import BRIEFS_SQL, METHOD, STEPS, answer_text, register, run_one_shot
from examples.long_brief.competent import competent, step_of
from examples.long_brief.topics import TOPICS
from outlast.testing.stub_model import StubReply, request_kind
from tests.unit.helpers import Bench

pytestmark = pytest.mark.slow  # real agent turns: a brief takes a few seconds


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    b.store.connection().execute(BRIEFS_SQL)
    yield b
    b.close()


def entries(stub) -> list[str | None]:
    """Which step each answer request was for, in the order they arrived."""
    return [step_of(body) for body in stub.requests if request_kind(body) == "entry"]


def failing(base, step: str, when=lambda: True, reply=None):
    """`base`, except that answer requests for `step` fail while `when()` holds."""
    reply = reply or StubReply(status=502, content="bad gateway")

    def script(body: dict) -> StubReply:
        if request_kind(body) == "entry" and step_of(body) == step and when():
            return reply
        return base(body)

    return script


def run_job(bench, key: str = "b1", *, timeout: float = 60.0, wait: float = 90.0, **options):
    register(bench.registry, timeout=timeout, clock=bench.clock, **options)
    bench.start()
    bench.submit(key, METHOD, topic=TOPICS[0])
    return bench.wait(key, "DONE", "DEAD", "REJECTED", timeout=wait)


def attempts(bench, key: str = "b1") -> dict[str, int]:
    return {row.name: row.attempts for row in bench.store.steps(key)}


def test_twenty_topics_and_five_turns():
    assert len(TOPICS) == len(set(TOPICS)) == 20 and all(topic.strip() for topic in TOPICS)
    assert STEPS == ("plan", "section_1", "section_2", "section_3", "check")


def test_one_shot_writes_a_brief_in_five_turns(stub):
    stub.script = competent()
    out = run_one_shot(TOPICS[0], key="b1", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (True, 5, None)
    brief = out["brief"]
    assert brief["title"] and len(brief["sections"]) == 3 and brief["verdict"] == "pass"
    for heading, text in brief["sections"]:
        assert heading and len(text.split()) > 5 and not text.startswith("openminion:")
    assert entries(stub) == list(STEPS)  # five answer requests, one per turn, in order


def test_one_shot_ends_at_the_first_failed_turn(stub):
    stub.script = failing(competent(), "section_2")
    out = run_one_shot(TOPICS[0], key="b1", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"], out["brief"]) == (False, 2, "ProviderError", None)
    assert "section_3" not in entries(stub) and "check" not in entries(stub)


def test_the_workflow_finishes_and_saves_the_brief_once(stub, bench):
    stub.script = competent()
    job = run_job(bench)
    assert job.state == "DONE", job.error
    rows = bench.store.connection().execute("SELECT job_key, title, body, verdict FROM briefs").fetchall()
    assert len(rows) == 1 and rows[0][0] == "b1" and rows[0][1] == job.result["title"] and rows[0][3] == "pass"
    assert "openminion:" not in rows[0][2] and job.result["words"] == len(rows[0][2].split())
    turns = [e for e in bench.store.events(job_key="b1") if e.kind == "agent_turn"]
    assert [e.step for e in turns] == list(STEPS) and all(e.data["ok"] for e in turns)
    assert entries(stub) == list(STEPS)


def test_the_workflow_picks_up_after_failed_turns_without_repeating_finished_ones(stub, bench):
    def first_two_tries() -> bool:
        return attempts(bench).get("section_2", 0) <= 2

    stub.script = failing(competent(), "section_2", when=first_two_tries)
    job = run_job(bench)
    assert job.state == "DONE", job.error
    assert attempts(bench)["section_2"] == 3
    asked = entries(stub)
    assert asked.count("plan") == 1 and asked.count("section_1") == 1  # finished turns were not run again
    assert asked.count("section_3") == 1 and asked.count("check") == 1


def enveloped(base):
    """`base`, with every answer written as the arguments of OpenMinion's respond call in
    the visible reply: what oss-20b did on Cortensor's Portal in most turns."""

    def script(body: dict) -> StubReply:
        reply = base(body)
        if request_kind(body) != "entry" or reply.status != 200 or not reply.content:
            return reply
        return StubReply(content=json.dumps({"answer": reply.content, "freshness": "local_only"}))

    return script


def test_a_plan_with_too_many_headings_is_read_at_once_the_same_in_both_ways(stub, bench):
    """OpenMinion does not send the output schema to the model (finding B7), so a model can
    keep returning a shape the typed agent refuses. The refused reply is read by the
    lenient reader in the same attempt, in the plain script as in the job: no request more."""
    four = '{"title": "Lighting for layers", "sections": ["Why", "How long", "Which lamps", "Costs"]}'
    stub.script = failing(competent(), "plan", reply=StubReply(content=four))

    out = run_one_shot(TOPICS[0], key="shot", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (True, 5, None)
    assert [heading for heading, _ in out["brief"]["sections"]] == ["Why", "How long", "Which lamps"]

    job = run_job(bench)
    assert job.state == "DONE", job.error
    assert attempts(bench)["plan"] == 1
    [plan_turn] = [e for e in bench.store.events(job_key="b1") if e.kind == "agent_turn" and e.step == "plan"]
    assert plan_turn.data["ok"] and plan_turn.data["used_fallback"]
    assert bench.store.outputs("b1")["plan"]["sections"] == ["Why", "How long", "Which lamps"]
    assert entries(stub).count("plan") == 2  # one request each: the plain script's and the job's


def test_answers_written_as_openminions_respond_arguments_are_read_in_both_ways(stub, bench):
    stub.script = enveloped(competent())

    out = run_one_shot(TOPICS[0], key="shot", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (True, 5, None)
    assert out["brief"]["verdict"] == "pass" and out["brief"]["title"] == TOPICS[0]
    for _, text in out["brief"]["sections"]:
        assert "freshness" not in text and not text.startswith("{")

    job = run_job(bench)
    assert job.state == "DONE", job.error
    assert attempts(bench) == {name: 1 for name in (*STEPS, "save")}
    body = bench.store.connection().execute("SELECT body FROM briefs").fetchone()[0]
    assert "freshness" not in body and '"answer"' not in body


def test_a_reply_no_reader_can_read_ends_the_plain_script_and_the_job_asks_again(stub, bench):
    """One of the replies oss-20b gave to the plan turn on the Portal."""
    stray = StubReply(content="We just need direct response.")
    stub.script = failing(competent(), "plan", reply=stray)
    out = run_one_shot(TOPICS[0], key="shot", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (False, 0, "AgentOutputValidationError")

    stub.script = failing(competent(), "plan", when=lambda: attempts(bench).get("plan", 0) <= 1, reply=stray)
    job = run_job(bench)
    assert job.state == "DONE", job.error
    assert attempts(bench)["plan"] == 2


def test_a_turn_that_hangs_is_ended_and_tried_again(stub, bench):
    held = []

    def once() -> bool:
        held.append(1)
        return len(held) == 1

    slow = StubReply(content="This answer comes far too late to be of any use to anyone.", delay=7.0)
    stub.script = failing(competent(), "section_1", when=once, reply=slow)
    out = run_one_shot(TOPICS[0], key="shot", timeout=3)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (False, 1, "TurnTimeoutError")

    held.clear()
    job = run_job(bench, timeout=3)
    assert job.state == "DONE", job.error
    assert attempts(bench)["section_1"] == 2


def test_replies_that_stay_empty_fail_the_turn_and_the_job_tries_again(stub, bench):
    empty = StubReply(content="")
    stub.script = failing(competent(), "section_1", reply=empty)
    out = run_one_shot(TOPICS[0], key="shot", timeout=60)
    assert (out["ok"], out["turns_done"], out["error_type"]) == (False, 1, "ProviderError")

    stub.script = failing(competent(), "section_1", when=lambda: attempts(bench).get("section_1", 0) <= 1, reply=empty)
    job = run_job(bench)
    assert job.state == "DONE", job.error
    assert attempts(bench)["section_1"] == 2 and bench.worker is not None


def test_a_turn_that_never_answers_uses_up_its_budget_and_the_job_rests_as_dead(stub, bench):
    stub.script = failing(competent(), "section_1")
    job = run_job(bench, budget=3)
    assert job.state == "DEAD" and job.error["type"] == "ProviderError"
    assert attempts(bench) == {"plan": 1, "section_1": 3}  # the plan is kept; nothing after the dead turn ran
    assert bench.store.connection().execute("SELECT COUNT(*) FROM briefs").fetchone()[0] == 0


def test_a_job_without_a_topic_is_rejected_before_any_request(stub, bench):
    register(bench.registry, timeout=60, clock=bench.clock)
    bench.start()
    bench.submit("b1", METHOD, subject="no topic here")
    job = bench.wait("b1", "DONE", "DEAD", "REJECTED")
    assert job.state == "REJECTED" and stub.requests == []


def test_the_stub_can_answer_through_openminions_respond_call(stub):
    stub.script = competent(through_respond=True)
    out = run_one_shot(TOPICS[1], key="b2", timeout=60)
    assert out["ok"], out
    kinds = [request_kind(body) for body in stub.requests]
    assert "freshness_classify" not in kinds  # the reply shape that needs no classifier request


def test_a_failure_rate_is_decided_by_the_seed_and_the_requests_number():
    def outcomes(seed: int) -> list[int]:
        script = competent(fail_rate=0.5, seed=seed)
        body = {"tool_choice": "auto", "messages": [{"role": "user", "content": "Task: plan. Topic: x"}]}
        return [script(body).status for _ in range(40)]

    assert outcomes(1) == outcomes(1) != outcomes(2)
    assert 8 <= outcomes(1).count(502) <= 32


@pytest.mark.canary
def test_a_plain_answer_comes_back_with_a_speaker_prefix(stub):
    """Finding: the text of an untyped turn's result starts with the agent's id and a colon
    ("openminion: ..."), although the model sent only the answer. `answer_text` removes it.
    If this fails OpenMinion stopped adding the prefix and `answer_text` can go."""
    stub.script = lambda body: StubReply(content="Layers need sixteen hours of light.")
    with Agent(instructions="Be brief.", session_id=f"prefix-{time.time_ns()}") as agent:
        result = agent.run("How much light do layers need?", timeout_seconds=60)
    assert result.text == "openminion: Layers need sixteen hours of light."
    assert result.output == result.text
    assert answer_text(result.text) == "Layers need sixteen hours of light."
    assert answer_text("No prefix here: just text.") == "No prefix here: just text."
