"""Reproducible proofs for original non-security OpenMinion 0.1.24 bugs discovered during development."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from openminion import Agent, Handoff, tool
from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest
from openminion.modules.tool.errors import ToolRuntimeError
from openminion.modules.tool.registry import ToolRegistry


def test_finding1_cortensor_completion_ignores_config_tool_call_strategy() -> None:
    """Bug 1A: CortensorProvider._complete_via_completion_mode discards tool_call_strategy (`del tool_call_strategy`)."""
    provider = CortensorProvider()
    req = LLMRequest.model_validate(
        {
            "messages": [{"role": "user", "content": "audit contract"}],
            "tools": [{"name": "inspect_solidity_contract", "description": "Inspect Solidity"}],
        }
    )
    captured: dict[str, Any] = {}

    def _fake_post(**kwargs: Any) -> dict[str, Any]:
        captured["payload"] = kwargs["payload"]
        return {"model": "gpt-oss-20b", "choices": [{"text": "clean"}]}

    with patch(
        "openminion.modules.llm.providers.cortensor.adapter._http_json_post",
        side_effect=_fake_post,
    ):
        provider.complete(
            req,
            {
                "model": "gpt-oss-20b",
                "base_url": "https://router.example/api/v2/completions",
                "api_mode": "cortensor_completion",
                "session_id": 35,
                "tool_call_strategy": "native",
            },
        )

    assert "Tool-calling contract:" in captured["payload"]["prompt"]


def test_finding1_cortensor_non_positive_empty_result_max_attempts_crashes_assertion_error() -> None:
    """Bug 1B: empty_result_max_attempts=0 skips loop and crashes with bare AssertionError at adapter.py:198."""
    provider = CortensorProvider()
    req = LLMRequest.model_validate({"messages": [{"role": "user", "content": "hello"}]})
    with patch(
        "openminion.modules.llm.providers.cortensor.adapter._http_json_post",
        return_value={"model": "gpt-oss-20b", "choices": [{"message": {"content": "ok"}}]},
    ):
        with pytest.raises(AssertionError):
            provider.complete(
                req,
                {
                    "model": "gpt-oss-20b",
                    "base_url": "http://localhost:8080/api/v2/chat/completions",
                    "api_mode": "openai_chat",
                    "empty_result_max_attempts": 0,
                },
            )


def test_finding1_cortensor_empty_exhaustion_omits_trace_id_and_attempts() -> None:
    """Bug 1C: openai_chat empty exhaustion re-raises early so lines 185-196 (trace_id/attempts) are unreachable."""
    provider = CortensorProvider()
    req = LLMRequest.model_validate({"messages": [{"role": "user", "content": "hello"}]})
    with (
        patch(
            "openminion.modules.llm.providers.cortensor.adapter._http_json_post",
            return_value={"model": "gpt-oss-20b", "choices": [{"message": {"content": ""}}]},
        ),
        patch("openminion.modules.llm.providers.cortensor.adapter.time.sleep"),
        pytest.raises(LLMCtlError) as exc_info,
    ):
        provider.complete(
            req,
            {
                "model": "gpt-oss-20b",
                "base_url": "http://localhost:8080/api/v2/chat/completions",
                "api_mode": "openai_chat",
                "empty_result_max_attempts": 2,
                "result_wait_attempts": 1,
            },
        )
    assert exc_info.value.code == "EMPTY_PAYLOAD"
    assert "trace_id" not in exc_info.value.details
    assert "attempts" not in exc_info.value.details


def test_finding2_agent_accepts_duplicate_decorated_tools_then_crashes_on_run() -> None:
    """Bug 2A: Agent.__init__ deduplicates self.tools but appends duplicate builders, crashing at run()."""

    class _DummyRuntime:
        def __init__(self) -> None:
            self.tools = ToolRegistry()

        def run_turn(self, **_: Any) -> dict[str, Any]:
            return {"body": "ok", "metadata": {}, "stats": {}}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_sol(path: str) -> str:
        return path

    agent_dup = Agent(runtime=_DummyRuntime(), tools=[read_sol, read_sol])
    assert agent_dup.tools == ["read_sol"]
    assert len(agent_dup._tool_family_builders) == 2
    with pytest.raises(ToolRuntimeError, match="Tool already registered: read_sol"):
        agent_dup.run("audit")


def test_finding2_agent_accepts_handoff_colliding_with_decorated_tool_then_crashes_on_run() -> None:
    """Bug 2B: Agent.__init__ does not reject Handoff resolved name colliding with decorated @tool name."""

    class _DummyRuntime:
        def __init__(self) -> None:
            self.tools = ToolRegistry()

        def run_turn(self, **_: Any) -> dict[str, Any]:
            return {"body": "ok", "metadata": {}, "stats": {}}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_sol(path: str) -> str:
        return path

    peer = Agent(runtime=_DummyRuntime(), name="peer")
    agent_collide = Agent(
        runtime=_DummyRuntime(),
        tools=[read_sol],
        handoffs=[Handoff(target=peer, name="read_sol")],
    )
    with pytest.raises(ToolRuntimeError, match="Tool already registered: read_sol"):
        agent_collide.run("audit")
