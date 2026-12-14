"""Minimal, deterministic proofs of 4 real upstream bugs in openminion==0.1.24.

Each test exercises the installed ``openminion`` 0.1.24 package directly and asserts
the exact buggy behavior documented in ``UPSTREAM-SDK-FINDINGS.md``.
"""

from __future__ import annotations

from threading import Event
from typing import Any

from pydantic import BaseModel
import pytest

from openminion import Agent, AgentOutputValidationError, Handoff, subagent, tool
from openminion.api.handoff import build_delegate_tool
from openminion.modules.tool.base import ToolExecutionContext
from openminion.modules.tool.framework import derive_tool_specs
from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call


class _CaptureRuntime:
    """Minimal stub runtime conforming to Agent's run_turn contract."""

    def __init__(self, reply_body: str = "ok") -> None:
        self.reply_body = reply_body
        self.last_payload: dict[str, Any] = {}
        self.last_kwargs: dict[str, Any] = {}

    def run_turn(self, *, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        self.last_payload = dict(payload)
        self.last_kwargs = dict(kwargs)
        return {
            "body": self.reply_body,
            "id": "res-1",
            "session_id": payload.get("session_id"),
            "metadata": {},
            "stats": {},
        }

    def close(self) -> None:
        return


def test_finding_1_subagent_drops_parent_agent_id() -> None:
    """Finding #1 (openminion/api/handoff.py:250-321): subagent() silently drops parent.agent_id."""
    runtime = _CaptureRuntime("child reply")
    parent = Agent(
        name="coordinator",
        agent_id="triage-cortensor-portal",
        runtime=runtime,
    )
    child = subagent(parent, name="repro_planner", instructions="Plan repro steps.")

    # BUG in openminion 0.1.24: child.agent_id is None instead of "triage-cortensor-portal"
    assert parent.agent_id == "triage-cortensor-portal"
    assert child.agent_id is None

    child.run("Inspect issue #418")
    # Consequently, the runtime payload omits agent_id and silently falls back to default agent!
    assert "agent_id" not in runtime.last_payload


def test_finding_2_structured_output_fails_when_prose_contains_earlier_json_object() -> None:
    """Finding #2 (openminion/api/agent.py:253-278, 443-456): _extract_json_object only tries first dict."""

    class _TriageOut(BaseModel):
        severity: str
        area: str

    # Realistic model reply: quotes an inline payload dict in prose before the real JSON answer.
    reply_with_earlier_dict = (
        'Reproduced with config {"debug": true}.\n\n'
        '```json\n'
        '{"severity": "P1-High", "area": "billing"}\n'
        "```"
    )
    agent = Agent(output_type=_TriageOut, runtime=_CaptureRuntime(reply_with_earlier_dict))

    # BUG in openminion 0.1.24: _extract_json_object stops at {"debug": true} and raises!
    with pytest.raises(AgentOutputValidationError):
        agent.run("Classify this bug")


def test_finding_3_execute_tool_spec_call_clobbers_explicit_none_arg_to_non_none_default() -> None:
    """Finding #3 (registry_toolspec.py:98-99): exclude_none=True silently overwrites explicit None."""
    observed: dict[str, Any] = {}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def search_issues(query: str, max_results: int | None = 10) -> dict[str, Any]:
        observed["max_results"] = max_results
        return {"ok": True, "max_results": max_results}

    (spec,) = derive_tool_specs(search_issues.tool_family_spec())
    result = execute_tool_spec_call(
        tool=spec,
        arguments={"query": "timeout", "max_results": None},
        context=ToolExecutionContext(
            channel="console",
            target="api-user",
            session_id="repro-finding-3",
        ),
    )

    assert result.ok is True
    # BUG in openminion 0.1.24: caller explicitly passed max_results=None,
    # but _validated_tool_arguments dumped with exclude_none=True so the tool received 10!
    assert observed["max_results"] == 10


def test_finding_4_handoff_delegate_tool_does_not_forward_cancel_timeout_or_approval() -> None:
    """Finding #4 (openminion/api/handoff.py:162-198): Handoff target.run() drops turn controls."""
    target_runtime = _CaptureRuntime("target done")
    target = Agent(name="stub_writer", runtime=target_runtime)
    handoff = Handoff(target=target)
    decl = build_delegate_tool(handoff)

    # Even if a parent turn has a timeout, cancel_event, or approval_callback,
    # build_delegate_tool._handler_fn(message) invokes handoff.target.run(message) with no kwargs.
    args = decl.args_model(message="write stub")
    payload = decl.handler(args, {"cancel_event": Event(), "timeout_seconds": 5})

    assert payload["ok"] is True
    assert "timeout_seconds" not in target_runtime.last_payload
    assert target_runtime.last_kwargs.get("cancel_event") is None
    assert target_runtime.last_kwargs.get("approval_callback") is None
