"""Tests for the OpenAI -> Gemini bridge translation (no network)."""

import json

from briefforge import bridge


def test_openai_to_gemini_plain():
    model, payload = bridge.openai_to_gemini(
        {
            "model": "gemini-flash-lite-latest",
            "messages": [
                {"role": "system", "content": "Be brief."},
                {"role": "user", "content": "Hello"},
            ],
        }
    )
    assert model == "gemini-flash-lite-latest"
    assert payload["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert payload["contents"] == [{"role": "user", "parts": [{"text": "Hello"}]}]
    assert "tools" not in payload


def test_openai_to_gemini_tools_and_choice():
    model, payload = bridge.openai_to_gemini(
        {
            "model": "gemini-flash-lite-latest",
            "messages": [{"role": "user", "content": "Weather?"}],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "get_weather",
                        "description": "Weather.",
                        "parameters": {
                            "type": "object",
                            "properties": {"city": {"type": "string"}},
                            "required": ["city"],
                            "additionalProperties": False,
                        },
                    },
                }
            ],
            "tool_choice": {"type": "function", "function": {"name": "get_weather"}},
            "temperature": 0.2,
            "max_tokens": 100,
        }
    )
    decl = payload["tools"][0]["functionDeclarations"][0]
    assert decl["name"] == "get_weather"
    assert "additionalProperties" not in decl["parameters"]
    assert payload["toolConfig"] == {
        "functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": ["get_weather"]}
    }
    assert payload["generationConfig"] == {"temperature": 0.2, "maxOutputTokens": 100}


def test_openai_to_gemini_tool_messages():
    _, payload = bridge.openai_to_gemini(
        {
            "model": "m",
            "messages": [
                {"role": "user", "content": "Weather in X?"},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "get_weather", "arguments": '{"city": "X"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_1", "content": "sunny, 30C"},
            ],
        }
    )
    contents = payload["contents"]
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["functionCall"]["name"] == "get_weather"
    assert contents[2]["role"] == "user"
    resp = contents[2]["parts"][0]["functionResponse"]
    assert resp["name"] == "get_weather"
    assert resp["response"]["result"] == "sunny, 30C"


def test_gemini_to_openai_text_and_tool_call():
    data = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Here is the weather."},
                        {"functionCall": {"name": "get_weather", "args": {"city": "X"}}},
                    ]
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 10,
            "candidatesTokenCount": 5,
            "totalTokenCount": 15,
        },
    }
    out = bridge.gemini_to_openai("gemini-flash-lite-latest", data, "chatcmpl-1")
    msg = out["choices"][0]["message"]
    assert "Here is the weather." in msg["content"]
    assert msg["tool_calls"][0]["function"]["name"] == "get_weather"
    assert json.loads(msg["tool_calls"][0]["function"]["arguments"]) == {"city": "X"}
    assert out["choices"][0]["finish_reason"] == "tool_calls"
    assert out["usage"]["total_tokens"] == 15


def test_gemini_to_openai_blocked_prompt():
    out = bridge.gemini_to_openai(
        "m", {"promptFeedback": {"blockReason": "SAFETY"}}, "chatcmpl-2"
    )
    assert out["choices"][0]["finish_reason"] == "content_filter"


def test_sse_chunks_shape():
    response = bridge.gemini_to_openai(
        "m",
        {"candidates": [{"content": {"parts": [{"text": "hi"}]}, "finishReason": "STOP"}]},
        "chatcmpl-3",
    )
    chunks = bridge._sse_chunks(response)
    assert chunks[-1] == "data: [DONE]"
    first = json.loads(chunks[0][len("data: "):])
    assert first["choices"][0]["delta"]["content"] == "hi"
