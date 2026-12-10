from __future__ import annotations

import json

import pytest

from openminion_triage.bridge import (
    BridgeConfig,
    BridgeRequestError,
    chat_request_to_responses,
    responses_to_chat_completion,
    task_update_repair_count,
    upstream_headers,
)


def test_system_message_becomes_instructions() -> None:
    payload = {
        "model": "gpt-6.2-astra",
        "messages": [
            {"role": "system", "content": "You are a triage assistant."},
            {"role": "user", "content": "Triage issue ISS-101"},
        ],
    }
    responses_payload = chat_request_to_responses(payload)
    assert responses_payload["instructions"] == "You are a triage assistant."
    assert responses_payload["input"] == [
        {"role": "user", "content": [{"type": "input_text", "text": "Triage issue ISS-101"}]}
    ]
    assert responses_payload["model"] == "gpt-6.2-astra"


def test_tools_and_tool_choice_are_translated() -> None:
    payload = {
        "model": "gpt-6.2-astra",
        "messages": [{"role": "user", "content": "go"}],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "read_issue",
                    "description": "Read an issue",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
        "tool_choice": {"type": "function", "function": {"name": "read_issue"}},
        "max_tokens": 512,
    }
    responses_payload = chat_request_to_responses(payload)
    assert responses_payload["tools"] == [
        {
            "type": "function",
            "name": "read_issue",
            "description": "Read an issue",
            "parameters": {"type": "object", "properties": {}},
        }
    ]
    assert responses_payload["tool_choice"] == "required"
    assert responses_payload["max_output_tokens"] == 512


def test_assistant_tool_call_and_tool_result_become_responses_items() -> None:
    payload = {
        "model": "gpt-6.2-astra",
        "messages": [
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "read_issue",
                            "arguments": "{\"issue_id\": \"ISS-101\"}",
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "ISS-101 crash"},
        ],
    }
    responses_payload = chat_request_to_responses(payload)
    assert responses_payload["input"][1] == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "read_issue",
        "arguments": "{\"issue_id\": \"ISS-101\"}",
    }
    assert responses_payload["input"][2] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": "ISS-101 crash",
    }


def test_streaming_requests_are_rejected() -> None:
    with pytest.raises(BridgeRequestError):
        chat_request_to_responses({"model": "gpt-6.2-astra", "messages": [], "stream": True})


def test_function_call_response_becomes_chat_tool_calls() -> None:
    responses_payload = {
        "id": "resp_1",
        "status": "completed",
        "created_at": 1795954623,
        "model": "gpt-6.2-astra",
        "output": [
            {
                "id": "fc_1",
                "type": "function_call",
                "status": "completed",
                "arguments": "{\"issue_id\": \"ISS-101\"}",
                "call_id": "call_9ijb",
                "name": "read_issue",
            }
        ],
        "usage": {"input_tokens": 237, "output_tokens": 21, "total_tokens": 258},
    }
    completion = responses_to_chat_completion(responses_payload, "gpt-6.2-astra")
    choice = completion["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    assert choice["message"]["content"] is None
    assert choice["message"]["tool_calls"] == [
        {
            "id": "call_9ijb",
            "type": "function",
            "function": {"name": "read_issue", "arguments": "{\"issue_id\": \"ISS-101\"}"},
        }
    ]
    assert completion["usage"] == {
        "prompt_tokens": 237,
        "completion_tokens": 21,
        "total_tokens": 258,
    }


def test_message_response_becomes_chat_content() -> None:
    responses_payload = {
        "id": "resp_2",
        "status": "completed",
        "model": "gpt-6.2-astra",
        "output": [
            {
                "type": "reasoning",
                "summary": [],
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "ISS-101 is a crash."}],
            },
        ],
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    }
    completion = responses_to_chat_completion(responses_payload, "gpt-6.2-astra")
    choice = completion["choices"][0]
    assert choice["finish_reason"] == "stop"
    assert choice["message"]["content"] == "ISS-101 is a crash."
    assert choice["message"]["tool_calls"] == []


def test_incomplete_response_maps_to_length_finish_reason() -> None:
    responses_payload = {
        "id": "resp_3",
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "model": "gpt-6.2-astra",
        "output": [],
    }
    completion = responses_to_chat_completion(responses_payload, "gpt-6.2-astra")
    assert completion["choices"][0]["finish_reason"] == "length"


def test_authorization_header_is_forwarded_and_originator_is_added() -> None:
    headers = upstream_headers({"Authorization": "Bearer secret-value"}, BridgeConfig())
    assert headers["Authorization"] == "Bearer secret-value"
    assert headers["originator"] == "codex_cli_rs"
    assert "secret-value" not in json.dumps({"originator": headers["originator"]})


def test_question_quote_is_dropped_from_task_update_sidecars() -> None:
    responses_payload = {
        "id": "resp_4",
        "status": "completed",
        "model": "gpt-6.2-astra",
        "output": [
            {
                "type": "function_call",
                "call_id": "call_2",
                "name": "read_issue",
                "arguments": json.dumps(
                    {
                        "issue_id": "ISS-101",
                        "task_update": {
                            "operation": "start",
                            "expected_revision": 0,
                            "user_quote": "Triage issue ISS-101",
                            "set_conditions": [
                                {
                                    "key": "issue_id",
                                    "quote": "ISS-101",
                                    "question_quote": "Which issue?",
                                }
                            ],
                        },
                    }
                ),
            }
        ],
    }
    assert task_update_repair_count(responses_payload) == 1
    completion = responses_to_chat_completion(responses_payload, "gpt-6.2-astra")
    tool_call = completion["choices"][0]["message"]["tool_calls"][0]
    arguments = json.loads(tool_call["function"]["arguments"])
    condition = arguments["task_update"]["set_conditions"][0]
    assert condition == {"key": "issue_id", "quote": "ISS-101"}
    assert arguments["issue_id"] == "ISS-101"


def test_question_quote_is_kept_when_repair_is_disabled() -> None:
    responses_payload = {
        "id": "resp_5",
        "status": "completed",
        "model": "gpt-6.2-astra",
        "output": [
            {
                "type": "function_call",
                "call_id": "call_3",
                "name": "read_issue",
                "arguments": json.dumps(
                    {
                        "issue_id": "ISS-101",
                        "task_update": {
                            "operation": "start",
                            "expected_revision": 0,
                            "user_quote": "Triage issue ISS-101",
                            "set_conditions": [
                                {
                                    "key": "issue_id",
                                    "quote": "ISS-101",
                                    "question_quote": "Which issue?",
                                }
                            ],
                        },
                    }
                ),
            }
        ],
    }
    completion = responses_to_chat_completion(
        responses_payload, "gpt-6.2-astra", repair_task_update=False
    )
    tool_call = completion["choices"][0]["message"]["tool_calls"][0]
    arguments = json.loads(tool_call["function"]["arguments"])
    condition = arguments["task_update"]["set_conditions"][0]
    assert condition["question_quote"] == "Which issue?"
