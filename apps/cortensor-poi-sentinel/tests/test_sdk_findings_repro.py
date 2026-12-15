"""Regression tests reproducing verifiable OpenMinion 0.1.26 Cortensor SDK findings."""

from __future__ import annotations

from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message


def test_finding_automode_misclassifies_chat_completions_url() -> None:
    """Reproduce Finding #1: api_mode='auto' treats /v1/chat/completions as cortensor_completion."""
    provider = CortensorProvider()
    try:
        mode = provider._resolve_api_mode(
            configured_mode="auto",
            base_url="http://127.0.0.1:8080/v1/chat/completions",
        )
        assert mode == "cortensor_completion"
    finally:
        provider.close()


def test_finding_offchain_pending_detector_false_positive_with_valid_text() -> None:
    """Reproduce Finding #2: valid answer mentioning urn:blob + s3/not found triggers retry."""
    provider = CortensorProvider()
    try:
        payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Diagnostic summary: urn:blob object was checked on s3 and is valid.",
                    }
                }
            ]
        }
        assert provider._response_has_text_or_tool_calls(payload) is True
        assert provider._looks_like_offchain_result_pending(payload) is True
    finally:
        provider.close()


def test_finding_completion_prompt_labels_trailing_tool_message_as_user() -> None:
    """Reproduce Finding #3: _build_completion_prompt emits 'user:' for trailing role='tool'."""
    provider = CortensorProvider()
    try:
        req = LLMRequest(
            model="gpt-oss-20b",
            messages=[
                Message(role="user", content="Check status"),
                Message(role="tool", content='{"ok": true}'),
            ],
        )
        prompt = provider._build_completion_prompt(req)
        assert 'user: {"ok": true}' in prompt
    finally:
        provider.close()
