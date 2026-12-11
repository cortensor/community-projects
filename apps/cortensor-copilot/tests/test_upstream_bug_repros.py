"""
Deterministic reproduction tests for 5 verified upstream bugs in openminion 0.1.25 (commit a9a798c).

These tests assert the CURRENT buggy behavior on untouched openminion 0.1.25 so reviewers can
reproduce every finding in <1 second with zero external keys, and compare against our companion
fix patches in `patches/`.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from openminion import Agent, Handoff, tool
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.services.bootstrap.provider_setup import ProviderSetupRequest, build_provider_setup
from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call
from openminion.services.health.probes import _cortensor_completion_mode
from openminion.services.runtime.ingress.timeout import resolve_timeout_seconds


def test_bug1_cortensor_url_doubling_and_mode_misclassification():
    """Bug #1: /v1/chat/completions doubles to /v1/chat/chat/completions & auto mode misclassifies it."""
    p = CortensorProvider()
    chat_url = "https://api.cortensor.app/v1/chat/completions"

    # Untouched 0.1.25 mangles URL into /chat/chat/completions
    assert p._resolve_openai_chat_url(chat_url) == "https://api.cortensor.app/v1/chat/chat/completions"
    # Untouched 0.1.25 misclassifies /v1/chat/completions as cortensor_completion
    assert p._resolve_api_mode(configured_mode="auto", base_url=chat_url) == "cortensor_completion"
    # Untouched 0.1.25 misclassifies trailing-slash /api/v2/completions/ as openai_chat
    assert p._resolve_api_mode(configured_mode="auto", base_url="http://127.0.0.1:8080/api/v2/completions/") == "openai_chat"
    # Health probe shares exact same flaw
    assert _cortensor_completion_mode(api_mode="auto", base_url=chat_url) is True


def test_bug2_cortensor_portal_480s_timeout_clamped_to_45s_and_nan_bypass(tmp_path: Path):
    """Bug #2: cortensor-portal configures timeout_seconds=480 yet resolve_timeout_seconds clamps to 45.0s; NaN bypasses <= 0 check."""
    res = build_provider_setup(
        ProviderSetupRequest(
            preset_id="cortensor-portal",
            agent_id="portal",
            config_path=str(tmp_path / "agents.json"),
            home_root=tmp_path,
            data_root=tmp_path / ".openminion",
            env={"CORTENSOR_API_KEY": "test-key"},
        )
    )
    assert res.config.providers.openai.timeout_seconds == 480
    resolved = resolve_timeout_seconds(
        payload={"message": "hello"},
        default_seconds=res.config.gateway.api_turn_timeout_seconds,
        config=res.config,
        agent_id="portal",
    )
    # Untouched 0.1.25 clamps Portal 480s down to 45.0s
    assert resolved == 45.0

    # Untouched 0.1.25 accepts non-finite NaN timeout without raising TurnRequestError
    nan_val = resolve_timeout_seconds(
        payload={"message": "hello", "timeout_seconds": "nan"},
        default_seconds=45,
        config=res.config,
        agent_id="portal",
    )
    assert math.isnan(nan_val)


def test_bug3_tool_exclude_none_crashes_nullable_required_and_corrupts_default():
    """Bug #3: execute_tool_spec_call dumps model_dump(exclude_none=True), crashing T|None and corrupting T|None=default."""
    @tool(min_scope="READ_ONLY", idempotent=True)
    def update_label(node_id: str, label: str | None) -> str:
        return f"{node_id}:{label}"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_nodes(query: str, limit: int | None = 10) -> str:
        return f"{query}:{limit}"

    from openminion.modules.tool.base import ToolExecutionContext

    ctx = ToolExecutionContext(channel="test", target="u1")
    r1 = execute_tool_spec_call(tool=update_label.tool_decl, arguments={"node_id": "n1", "label": None}, context=ctx)
    assert r1.ok is False
    assert "Field required" in str(r1.error)

    r2 = execute_tool_spec_call(tool=list_nodes.tool_decl, arguments={"query": "gpu", "limit": None}, context=ctx)
    assert r2.ok is True
    # Untouched 0.1.25 silently turns explicit limit=None into limit=10!
    assert r2.data["result"] == "gpu:10"


def test_bug4_cortensor_empty_result_max_attempts_zero_raises_assertion_error():
    """Bug #4: empty_result_max_attempts=0 skips loop and crashes with raw AssertionError."""
    from openminion.modules.llm.schemas import LLMRequest, Message

    p = CortensorProvider()
    req = LLMRequest(
        messages=[Message(role="user", content="hi")],
        model="gpt-oss-20b",
    )
    with pytest.raises(AssertionError):
        p.complete(
            req,
            config={
                "base_url": "http://127.0.0.1:8080/api/v2/completions",
                "api_mode": "cortensor_completion",
                "session_id": 1,
                "empty_result_max_attempts": 0,
            },
        )


def test_bug5_handoff_whitespace_instructions_raises_index_error():
    """Bug #5: Handoff.resolved_description() raises IndexError on whitespace-only target instructions."""
    h = Handoff(target=Agent(name="worker", instructions="   \n  "))
    with pytest.raises(IndexError):
        h.resolved_description()


def test_finding6_closure_judgment_rejects_dict_final_answer():
    """Finding #6: ClosureJudgment.final_answer (str | None) rejects JSON dict payloads emitted for output_type=BaseModel."""
    from pydantic import ValidationError
    from openminion.modules.brain.schemas.closure import ClosureJudgment

    with pytest.raises(ValidationError):
        ClosureJudgment.model_validate({
            "satisfied": True,
            "reason": "diagnostics complete",
            "next_action": "close",
            "final_answer": {"status": "blocked", "findings": []},
        })
