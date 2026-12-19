"""OpenMinion's own tool API, exercised offline: what a turn that calls one tool costs."""

from __future__ import annotations

import time

import pytest
from openminion import Agent, tool

from outlast.testing.stub_model import StubReply

FRESH = {
    "domain": "general", "time_sensitive": False, "needs_live_data": False, "needs_sources": False,
    "needs_exact_date": False, "answer_mode": "local_only", "confidence": 0.9,
}
ANSWER = "A crate usually sells for 4,500 to 5,500 naira."


def kind_of(body: dict) -> str:
    """Which request of a tool-using turn this is, told from the schema it must answer."""
    if body.get("tool_choice") == "auto":
        return "answer"
    properties = body["tools"][0]["function"]["parameters"]["properties"]
    for field, name in (
        ("remaining_work", "finalization_status"), ("satisfied", "satisfaction"),
        ("answer_mode", "freshness_classify"), ("items", "fact_extraction"), ("final_answer", "final_answer"),
    ):
        if field in properties:
            return name
    return "unknown"


def one_tool_then_answer(seen: list[dict]):
    """A model that calls `usual_prices` once, then answers, and gives each of
    OpenMinion's own follow-up requests a valid reply."""
    replies = {
        "fact_extraction": {"items": []},
        "freshness_classify": FRESH,
        "finalization_status": {"status": "final_answer", "reasoning": "the tool result answers it"},
        "satisfaction": {"satisfied": True, "next_action": "close", "reason": "answered"},
        "final_answer": {"final_answer": ANSWER},
    }

    def script(body: dict) -> StubReply:
        kind = kind_of(body)
        seen.append({"kind": kind, "tools": [t["function"]["name"] for t in body.get("tools") or []]})
        if kind in replies:
            return StubReply(tool_arguments=replies[kind])
        called = any(m.get("role") == "tool" for m in body["messages"])
        return StubReply(content=ANSWER) if called else StubReply(tool_name="usual_prices", tool_arguments={})

    return script


@pytest.mark.canary
def test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests(stub):
    """A plain turn costs two or three model requests on 0.1.27 (see test_stub_agent).
    The same turn with one call to a READ_ONLY tool costs eight, even when the model
    answers every one of them validly: fact extraction, the answer request that calls the
    tool, the freshness classifier, two more answer requests, a finalization status, a
    satisfaction verdict and a final-answer request.

    This is why Farmhand's two readers have no tools: the Cortensor Portal preset sends
    each request once (see tests/examples/test_profiles.py), so every one of the eight is a
    chance to lose the turn, and live each took one to two and a half minutes. What a
    reader would have looked up is checked by code after the reading instead.

    If this fails, OpenMinion changed what a tool call costs: re-measure and update
    WHAT_WE_LEARNED.md."""
    ran: list[int] = []

    @tool(min_scope="READ_ONLY", description="The usual price range of a crate of eggs on this farm, in naira.")
    def usual_prices() -> dict:
        ran.append(1)
        return {"low": 4500, "high": 5500}

    seen: list[dict] = []
    stub.script = one_tool_then_answer(seen)
    with Agent(
        instructions="You answer questions about a poultry farm.", tools=[usual_prices],
        session_id=f"tool-{time.time_ns()}",
    ) as agent:
        result = agent.run("What is the usual price of a crate?", timeout_seconds=60)

    assert ran == [1]  # a READ_ONLY tool runs without an approval callback, once
    assert result.text == f"openminion: {ANSWER}"
    assert [request["kind"] for request in seen] == [
        "fact_extraction", "answer", "freshness_classify", "answer", "answer",
        "finalization_status", "satisfaction", "final_answer",
    ]
    # The agent's own tools replace OpenMinion's eight built-in ones on the answer requests.
    assert {tuple(r["tools"]) for r in seen if r["kind"] == "answer"} == {("usual_prices",)}
