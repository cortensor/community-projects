import json

from andal import claude as C

REQ = {"model": "claude-haiku", "max_tokens": 500, "temperature": 0.2,
       "messages": [{"role": "system", "content": "be brief"},
                    {"role": "user", "content": "order A-104?"},
                    {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "call_1", "type": "function", "function": {"name": "lookup_order", "arguments": '{"order_id": "A-104"}'}}]},
                    {"role": "tool", "tool_call_id": "call_1", "content": "ships friday"}],
       "tools": [{"type": "function", "function": {"name": "lookup_order", "description": "d",
                                                    "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}}}}],
       "tool_choice": {"type": "function", "function": {"name": "lookup_order"}}}


def test_request_translation():
    out = C.to_anthropic(REQ, "claude-haiku-5-5")
    assert out["system"] == "be brief" and "temperature" not in out
    assert [m["role"] for m in out["messages"]] == ["user", "assistant", "user"]
    assert out["messages"][1]["content"][0] == {"type": "tool_use", "id": "call_1", "name": "lookup_order", "input": {"order_id": "A-104"}}
    assert out["messages"][2]["content"][0]["tool_use_id"] == "call_1"
    assert out["tools"][0]["input_schema"]["properties"] == {"order_id": {"type": "string"}}
    assert out["tool_choice"] == {"type": "tool", "name": "lookup_order"} and out["thinking"] == {"type": "disabled"}


def test_auto_choice_keeps_thinking_default_and_leading_user_is_ensured():
    out = C.to_anthropic({"messages": [{"role": "system", "content": "s"}], "tools": REQ["tools"], "tool_choice": "auto"}, "m")
    assert "thinking" not in out and "tool_choice" not in out and out["messages"][0]["role"] == "user"


def test_response_translation():
    msg = {"id": "msg_1", "stop_reason": "tool_use", "usage": {"input_tokens": 10, "output_tokens": 5},
           "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Checking."},
                       {"type": "tool_use", "id": "toolu_1", "name": "lookup_order", "input": {"order_id": "A-104"}}]}
    out = C.to_openai(msg, "claude-haiku")
    choice = out["choices"][0]
    assert choice["finish_reason"] == "tool_calls" and choice["message"]["content"] == "Checking."
    assert json.loads(choice["message"]["tool_calls"][0]["function"]["arguments"]) == {"order_id": "A-104"}
    assert out["usage"]["total_tokens"] == 15
