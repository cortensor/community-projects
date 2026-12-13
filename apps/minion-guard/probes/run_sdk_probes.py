"""Deterministic OpenMinion 0.1.26 SDK probes & minimal bug reproductions (zero network/LLM cost)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from openminion.modules.llm.schemas import LLMRequest, LLMResponse, Message, ResponseError, ToolCall
from openminion.modules.llm.runtime.flow import _call_with_retries
from openminion.modules.brain.loop.tools.runtime import _normalize_finalization_status_response
from openminion.modules.brain.loop.tools.postprocess.engine import AdaptiveLoopRunnerPostprocessMixin


def probe_1_flow_retries_non_retryable_404() -> dict[str, object]:
    """Reproduce: flow._call_with_retries() retries HTTP 404 PROVIDER_ERROR even when retryable=False."""
    attempts: list[int] = []

    class FakeClient:
        class llmctl:
            class registry:
                @staticmethod
                def get(_name: str):
                    return object()

        @staticmethod
        def _retry_config(_overrides):
            return (2, 1)  # 2 retries, 1ms backoff

        @staticmethod
        def _emit_operation(**_kwargs):
            return None

        @staticmethod
        def _error_response(**kwargs):
            return LLMResponse(
                ok=False,
                provider=kwargs.get("provider", "openai"),
                model=kwargs.get("model", "nonexistent-model"),
                error=ResponseError(code=kwargs["code"], message=kwargs["message"]),
            )

    fake_cfg = {"model": "nonexistent-model"}
    fake_req = LLMRequest(model="nonexistent-model", messages=[Message(role="user", content="hi")])

    def fake_attempt(*_args, **_kwargs):
        attempts.append(1)
        return LLMResponse(
            ok=False,
            provider="openai",
            model="nonexistent-model",
            error=ResponseError(
                code="PROVIDER_ERROR",
                message="openai request failed with HTTP 404: Model not found",
                details={"status_code": 404, "retryable": False},
            ),
        )

    with (
        patch("openminion.modules.llm.runtime.flow._provider_call_request_and_config", return_value=(fake_req, fake_cfg)),
        patch("openminion.modules.llm.runtime.flow._provider_attempt_extra", return_value={}),
        patch("openminion.modules.llm.runtime.flow._complete_provider_attempt", side_effect=fake_attempt),
        patch("openminion.modules.llm.runtime.flow._emit_provider_result"),
    ):
        resp = _call_with_retries(FakeClient(), "openai", "nonexistent-model", fake_req, {})

    return {
        "probe": "flow_retries_non_retryable_404_provider_error",
        "upstream_issue": "openminion/openminion#1019 (reproduced on 0.1.26, not re-filed)",
        "expected_attempts": 1,
        "actual_attempts": len(attempts),
        "bug_reproduced": len(attempts) > 1,
        "error_code": resp.error.code if resp.error else None,
        "error_retryable_flag": resp.error.details.get("retryable") if resp.error else None,
        "details": resp.error.details if resp.error else None,
    }


def probe_2_finalization_status_tool_call_unhandled() -> dict[str, object]:
    """Reproduce: _normalize_finalization_status_response ignores native tool_call 'finalization_status'."""
    fake_resp = LLMResponse(
        ok=True,
        provider="anthropic",
        model="claude-opus-4-6",
        output_text="",
        tool_calls=[
            ToolCall(
                id="call_fin_1",
                name="finalization_status",
                arguments={"status": "final_answer", "reasoning": "completed audit"},
            )
        ],
    )
    normalized = _normalize_finalization_status_response(fake_resp)
    remaining_tools = [tc.name for tc in (normalized.tool_calls or [])]

    postprocessor = AdaptiveLoopRunnerPostprocessMixin.__new__(AdaptiveLoopRunnerPostprocessMixin)
    postprocessor.active_tool_specs = []
    postprocessor.allowed_tools = ["scan_workspace_layout"]
    postprocessor.tool_request_enabled = False
    postprocessor.requestable_specs_by_name = {}
    postprocessor.profile = SimpleNamespace(profile_name="default", mode_name="act_loop_adaptive")
    postprocessor.public_mode_tag = "act_loop_adaptive"
    postprocessor.loop_state = SimpleNamespace(messages=[], termination_reason=None, scratchpad={})
    postprocessor.loop_ctx = None

    with patch("openminion.modules.brain.loop.tools.postprocess.engine.emit_adaptive_status"):
        outcome = postprocessor._validate_tool_calls(normalized.tool_calls)

    return {
        "probe": "finalization_status_native_tool_call_not_consumed",
        "upstream_issue": "original (0 duplicates in openminion/openminion issues)",
        "expected_remaining_tool_calls": [],
        "actual_remaining_tool_calls": remaining_tools,
        "finalization_status_attr": getattr(normalized, "finalization_status", None),
        "postprocess_termination_reason": outcome.termination_reason if outcome else None,
        "postprocess_error_message": outcome.error_message if outcome else None,
        "bug_reproduced": (
            "finalization_status" in remaining_tools
            and outcome is not None
            and outcome.termination_reason == "disallowed_tool"
        ),
    }


def main() -> None:
    results = {
        "openminion_version": "0.1.26",
        "probes": [
            probe_2_finalization_status_tool_call_unhandled(),
            probe_1_flow_retries_non_retryable_404(),
        ],
    }
    out = Path(__file__).resolve().parent / "probe_results.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
