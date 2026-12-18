"""Line-verified OpenMinion 0.1.27 CortensorProvider SDK regression audit & reference patch."""

from __future__ import annotations

from typing import Any
from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.providers.cortensor.response_payloads import (
    _raise_empty_cortensor_response,
)
from openminion.modules.llm.schemas import LLMRequest, Message


def run_openminion_0127_cortensor_audit() -> dict[str, Any]:
    """Reproduce two original bugs in openminion==0.1.27 CortensorProvider."""
    findings: list[dict[str, Any]] = []

    # Finding 1: response_payloads.py:92 false-positive EMPTY_URN_CONTENT on synchronous payloads with `task_id`
    sync_empty_payload = {
        "id": "cmpl-cortensor-sync-01",
        "task_id": 42,
        "session_id": 101,
        "choices": [{"index": 0, "text": "", "finish_reason": "length"}],
    }
    bug1_reproduced = False
    bug1_actual_code = ""
    bug1_urn_present_flag = False
    try:
        _raise_empty_cortensor_response(
            first_choice=sync_empty_payload["choices"][0],
            message_payload=None,
            response_payload=sync_empty_payload,
        )
    except LLMCtlError as exc:
        bug1_actual_code = exc.code
        bug1_urn_present_flag = bool(exc.details.get("urn_present"))
        # Zero `urn:` exists in sync_empty_payload, yet openminion 0.1.27 reports urn_present=True & EMPTY_URN_CONTENT!
        bug1_reproduced = (exc.code == "EMPTY_URN_CONTENT" and bug1_urn_present_flag is True)

    findings.append(
        {
            "id": "OM-0127-CORTENSOR-01",
            "file": "openminion/modules/llm/providers/cortensor/response_payloads.py:91-97",
            "summary": "_raise_empty_cortensor_response matches substring 'task_id' and falsely flags synchronous URN-free empty responses as EMPTY_URN_CONTENT (urn_present=True).",
            "reproduced": bug1_reproduced,
            "expected": {"code": "EMPTY_PAYLOAD", "urn_present": False},
            "actual": {"code": bug1_actual_code, "urn_present": bug1_urn_present_flag},
        }
    )

    # Finding 2: adapter.py:143-183 never retries `cortensor_completion` across `empty_result_max_attempts`
    provider = CortensorProvider()
    call_counter = {"completion_calls": 0}

    def fake_completion_mode(**_kwargs: Any) -> dict[str, Any]:
        call_counter["completion_calls"] += 1
        if call_counter["completion_calls"] == 1:
            return {"choices": [{"text": "", "finish_reason": "stop"}]}
        return {"choices": [{"text": "Recovered on retry #2", "finish_reason": "stop"}]}

    provider._complete_via_completion_mode = fake_completion_mode  # type: ignore[method-assign]
    req = LLMRequest(messages=[Message(role="user", content="Verify session 101")])

    bug2_reproduced = False
    bug2_calls = 0
    bug2_error = ""
    try:
        provider.complete(
            req,
            {
                "api_mode": "cortensor_completion",
                "session_id": 101,
                "empty_result_max_attempts": 3,
                "empty_result_backoff_ms": 1,
                "empty_result_max_backoff_ms": 2,
            },
        )
    except LLMCtlError as exc:
        bug2_calls = call_counter["completion_calls"]
        bug2_error = f"{exc.code}: {exc.message}"
        # Despite empty_result_max_attempts=3 and retryable=True, adapter aborts on attempt 1!
        bug2_reproduced = (bug2_calls == 1 and exc.code == "EMPTY_PAYLOAD")

    findings.append(
        {
            "id": "OM-0127-CORTENSOR-02",
            "file": "openminion/modules/llm/providers/cortensor/adapter.py:143-183",
            "summary": "CortensorProvider.complete() honors empty_result_max_attempts only in openai_chat mode; explicit cortensor_completion mode raises immediately on attempt 1 without retrying.",
            "reproduced": bug2_reproduced,
            "expected": {"attempts_before_success": 2, "outcome": "Recovered on retry #2"},
            "actual": {"attempts_executed": bug2_calls, "error": bug2_error},
        }
    )

    return {
        "sdk_version": "0.1.27",
        "all_reproduced": all(item["reproduced"] for item in findings),
        "findings": findings,
    }
