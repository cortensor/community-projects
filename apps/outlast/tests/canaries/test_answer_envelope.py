"""Upstream canary: a model that writes the arguments of OpenMinion's `respond` tool as its
visible reply gets the whole object handed back as the answer (upstream #1219, and #1168 for
what it does to `output_type`).

OpenMinion 0.1.27 asks the model to answer by calling `respond(answer, freshness)` and takes
the answer only from that tool call (modules/brain/loop/entry.py). On the Cortensor Portal,
oss-20b wrote those arguments as plain content in five of six plan replies
(docs/results/live-portal.md). Then the object is the reply text, the freshness follow-up
request is still sent, and an `output_type` is checked against the envelope instead of the
answer inside it. When a release opens the envelope itself, this canary fails, and
`answer_of` and the envelope handling of `json_candidates` in outlast/agent_turn.py can go.
"""

from __future__ import annotations

import json
import time

import pytest
from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel

from outlast.testing.stub_model import StubReply, request_kind

pytestmark = pytest.mark.canary

FRESHNESS = {"domain": "general", "time_sensitive": False, "needs_live_data": False,
             "needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only"}


def replying(answer: str, *, as_text: bool):
    """A model that gives `answer` through the respond call, or writes the call's arguments
    as its reply. It answers the freshness follow-up properly either way."""

    def script(body: dict) -> StubReply:
        kind = request_kind(body)
        if kind == "freshness_classify":
            return StubReply(tool_arguments={**FRESHNESS, "confidence": 0.9})
        if kind == "fact_extraction":
            return StubReply(tool_arguments={"items": []})
        if as_text:
            return StubReply(content=json.dumps({"answer": answer, "freshness": "local_only"}))
        return StubReply(tool_name="respond", tool_arguments={"answer": answer, "freshness": FRESHNESS})

    return script


def turn(stub, answer: str, *, as_text: bool, output_type=None):
    stub.script = replying(answer, as_text=as_text)
    with Agent(instructions="Be brief.", output_type=output_type,
               session_id=f"canary-envelope-{time.time_ns()}") as agent:
        result = agent.run("say hi", timeout_seconds=60)
    return result, [request_kind(request) for request in stub.requests]


class Word(BaseModel):
    word: str


class Report(BaseModel):
    events: list[str] = []


def test_respond_arguments_written_as_text_come_back_as_the_whole_answer(stub):
    called, requests = turn(stub, "The hens are fine.", as_text=False)
    assert called.text.removeprefix("openminion: ") == "The hens are fine."
    assert requests == ["entry"]

    stub.reset()
    written, requests = turn(stub, "The hens are fine.", as_text=True)
    assert json.loads(written.text.removeprefix("openminion: ")) == {
        "answer": "The hens are fine.", "freshness": "local_only"
    }
    assert requests == ["entry", "freshness_classify"]  # and the follow-up is paid for as well


def test_a_typed_turn_checks_the_envelope_and_not_the_answer_inside_it(stub):
    called, _ = turn(stub, '{"word": "hi"}', as_text=False, output_type=Word)
    assert called.output == Word(word="hi")

    stub.reset()
    with pytest.raises(AgentOutputValidationError) as refused:
        turn(stub, '{"word": "hi"}', as_text=True, output_type=Word)
    assert json.loads(refused.value.raw_text.removeprefix("openminion: "))["answer"] == '{"word": "hi"}'


def test_a_type_whose_fields_all_have_defaults_takes_the_envelope_for_an_empty_value(stub):
    called, _ = turn(stub, '{"events": ["3 birds died"]}', as_text=False, output_type=Report)
    assert called.output == Report(events=["3 birds died"])

    stub.reset()
    written, _ = turn(stub, '{"events": ["3 birds died"]}', as_text=True, output_type=Report)
    assert written.output == Report(events=[])  # validated, and what the model reported is gone
