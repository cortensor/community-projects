"""A real OpenMinion Agent runs fully offline against the stub model."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from openminion import Agent, ProviderError
from pydantic import BaseModel

from outlast.testing.stub_model import StubReply, request_kind


class Echo(BaseModel):
    word: str


def _turn(session: str, message: str = "say hi"):
    with Agent(
        instructions="Return JSON with one field, word.",
        output_type=Echo,
        session_id=f"{session}-{time.time_ns()}",
    ) as agent:
        return agent.run(message, timeout_seconds=60)


def test_trivial_typed_turn_offline(stub):
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    result = _turn("typed")
    assert result.output == Echo(word="hi")
    assert len(stub.requests) >= 1
    assert all(r["model"] == "stub-1" for r in stub.requests)


FARM_MESSAGE = "12 birds die for pen 3, we use 4 bag feed, sell 20 crate 4800 each"


def _purposes(result) -> dict[str, int]:
    raw = result.metadata.get("llm_call_counts_by_purpose")
    counts = json.loads(raw) if isinstance(raw, str) else dict(raw)
    return {k: v for k, v in counts.items() if v}


FRESHNESS = {"domain": "general", "time_sensitive": False, "needs_live_data": False,
             "needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only"}


def scripted(entry: str, classifier: str):
    """A model that answers the entry request with plain text or with OpenMinion's
    respond(answer, freshness) call, and the freshness classifier with plain text (which
    fails its schema) or a valid call."""

    def script(body: dict) -> StubReply:
        kind = request_kind(body)
        if kind == "fact_extraction":
            return StubReply(tool_arguments={"items": []})
        if kind == "entry" and entry == "respond":
            return StubReply(tool_name="respond", tool_arguments={"answer": "hi", "freshness": FRESHNESS})
        if kind == "freshness_classify" and classifier == "valid":
            return StubReply(tool_arguments={**FRESHNESS, "confidence": 0.9})
        return StubReply(content="hi")

    return script


# (entry reply, classifier reply) -> requests for a one-line report, and for a two-word message
REQUESTS_PER_TURN = {
    ("plain", "plain"): (4, 3),
    ("plain", "valid"): (3, 2),
    ("respond", "valid"): (2, 1),
}


@pytest.mark.canary
@pytest.mark.parametrize(("shape", "expected"), list(REQUESTS_PER_TURN.items()),
                         ids=["plain_text_replies", "valid_classifier_reply", "respond_call"])
def test_requests_per_turn_depend_on_how_the_model_replies(stub, shape, expected):
    """Finding B6 (upstream #777). One plain-answer turn costs between one and four model
    requests on 0.1.27, and the model's own replies decide which:

      - a message of 8 characters or more adds an automatic fact-extraction request
        (counted as `reflect`; off with brain.auto_fact_extraction.enabled=false);
      - an entry reply without the respond(answer, freshness) call adds a freshness
        classifier request;
      - a classifier reply that fails its schema adds a repair request.

    If this fails, OpenMinion changed what a turn costs: re-measure and update
    docs/upstream/issue-777-evidence.md and UPSTREAM.md."""
    stub.script = scripted(*shape)
    with Agent(instructions="Be brief.", session_id=f"count-{time.time_ns()}") as agent:
        long_turn = agent.run(FARM_MESSAGE, timeout_seconds=60)
    long_kinds = [request_kind(r) for r in stub.requests]
    stub.requests.clear()
    with Agent(instructions="Be brief.", session_id=f"count-{time.time_ns()}") as agent:
        short_turn = agent.run("say hi", timeout_seconds=60)
    short_kinds = [request_kind(r) for r in stub.requests]

    assert (len(long_kinds), len(short_kinds)) == expected
    assert long_kinds[:2] == ["fact_extraction", "entry"] and short_kinds[0] == "entry"
    assert sum(_purposes(long_turn).values()) == expected[0]  # OpenMinion's own count agrees
    assert sum(_purposes(short_turn).values()) == expected[1]
    assert _purposes(long_turn).get("reflect") == 1 and "reflect" not in _purposes(short_turn)


class Unusual(BaseModel):
    zzfield: str


@pytest.mark.canary
def test_output_type_schema_is_never_sent_to_the_model(stub):
    """Finding B7. `output_type` only validates the reply afterwards. The answer request
    carries no response_format, no tool for the schema, and the field names appear nowhere
    in the prompt, so the instructions must spell out the JSON shape themselves.
    If this fails, OpenMinion started sending the schema: the fallback prompts can shrink."""
    stub.script = lambda body: StubReply(content='{"zzfield": "hi"}')
    with Agent(
        instructions="Be brief.", output_type=Unusual, session_id=f"schema-{time.time_ns()}"
    ) as agent:
        result = agent.run("say hi", timeout_seconds=60)
    assert result.output == Unusual(zzfield="hi")
    entry = [r for r in stub.requests if r.get("tool_choice") == "auto"]
    assert len(entry) == 1
    assert entry[0].get("response_format") is None
    assert "zzfield" not in json.dumps(entry[0])


def test_scripted_failure_raises_provider_error(stub):
    stub.script = lambda body: StubReply(status=502, content="bad gateway")
    with pytest.raises(ProviderError):
        _turn("fail")
    assert len(stub.requests) >= 1


def test_user_global_config_untouched(stub):
    home = Path.home() / ".openminion"
    before = home.stat().st_mtime_ns if home.exists() else None
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    _turn("global")
    after = home.stat().st_mtime_ns if home.exists() else None
    assert before == after
    assert Path(os.environ["OPENMINION_HOME"]) != Path.home()
