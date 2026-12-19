"""Claude as a gateway upstream: OpenAI chat format <-> Anthropic Messages API.

Used for the bench's *control arm* and as a trust-gate validator: a frontier
model on the same tasks shows which failures belong to the open models' output
format rather than to the tasks. Calls go through the official ``anthropic``
SDK; credentials resolve the SDK's usual way (ANTHROPIC_API_KEY or an
``ant auth login`` profile), or from the upstream's ``api_key_env``.
"""

from __future__ import annotations

import json
import uuid

STOP = {"end_turn": "stop", "stop_sequence": "stop", "tool_use": "tool_calls",
        "max_tokens": "length", "refusal": "content_filter", "pause_turn": "stop"}


def _text(content) -> str:
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def to_anthropic(request: dict, model: str) -> dict:
    system, messages = [], []
    for m in request.get("messages") or []:
        role = m.get("role")
        if role in ("system", "developer"):
            system.append(_text(m.get("content")))
        elif role == "tool":
            messages.append({"role": "user", "content": [{
                "type": "tool_result", "tool_use_id": m.get("tool_call_id") or "unknown",
                "content": _text(m.get("content")) or "(empty)"}]})
        elif role == "assistant":
            blocks = [{"type": "text", "text": t} for t in [_text(m.get("content"))] if t]
            for call in m.get("tool_calls") or []:
                fn = call.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                blocks.append({"type": "tool_use", "id": call.get("id") or f"toolu_{uuid.uuid4().hex[:12]}",
                               "name": fn.get("name", ""), "input": args if isinstance(args, dict) else {}})
            if blocks:
                messages.append({"role": "assistant", "content": blocks})
        else:
            messages.append({"role": "user", "content": _text(m.get("content")) or "(empty)"})
    if not messages or messages[0]["role"] != "user":
        messages.insert(0, {"role": "user", "content": "(start)"})

    out = {"model": model, "max_tokens": int(request.get("max_tokens") or 4096), "messages": messages}
    if system:
        out["system"] = "\n\n".join(s for s in system if s)
    tools = [t["function"] for t in request.get("tools") or [] if isinstance(t, dict) and t.get("function")]
    if tools:
        out["tools"] = [{"name": f["name"], "description": f.get("description", ""),
                         "input_schema": f.get("parameters") or {"type": "object", "properties": {}}} for f in tools]
        choice = request.get("tool_choice")
        if choice == "none":
            out["tool_choice"] = {"type": "none"}
        elif choice == "required":
            out["tool_choice"] = {"type": "any"}
        elif isinstance(choice, dict) and (choice.get("function") or {}).get("name"):
            out["tool_choice"] = {"type": "tool", "name": choice["function"]["name"]}
        if out.get("tool_choice", {}).get("type") in ("any", "tool"):
            # forced tool use is incompatible with thinking; Haiku 5.5 allows disabling it
            # at its default effort. ponytail: models that reject forced tool_choice
            # (Opus 5.5, Sonnet 5.5) would need auto + an instruction instead.
            out["thinking"] = {"type": "disabled"}
    # temperature/top_p are dropped: current Claude models reject non-default sampling
    return out


def to_openai(message: dict, alias: str) -> dict:
    text, calls = [], []
    for block in message.get("content") or []:
        if block.get("type") == "text":
            text.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            calls.append({"id": block["id"], "type": "function",
                          "function": {"name": block["name"], "arguments": json.dumps(block.get("input") or {})}})
    msg = {"role": "assistant", "content": "".join(text) or None}
    if calls:
        msg["tool_calls"] = calls
    usage = message.get("usage") or {}
    return {"id": message.get("id") or f"chatcmpl-{uuid.uuid4().hex}", "object": "chat.completion",
            "model": alias, "choices": [{"index": 0, "message": msg,
                                         "finish_reason": STOP.get(message.get("stop_reason"), "stop")}],
            "usage": {"prompt_tokens": usage.get("input_tokens", 0), "completion_tokens": usage.get("output_tokens", 0),
                      "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0)}}


_clients: dict = {}


def post(request: dict, model: str, alias: str, api_key: str, timeout: float) -> tuple[int, dict | None, str]:
    """Same contract as ``Gateway._post``: (status, openai_body, raw_text)."""
    import anthropic

    client = _clients.get(api_key)
    if client is None:
        client = _clients[api_key] = (anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=0)
                                      if api_key else anthropic.Anthropic(timeout=timeout, max_retries=0))
    try:
        message = client.messages.create(**to_anthropic(request, model))
    except anthropic.APIStatusError as exc:
        body = exc.body if isinstance(exc.body, dict) else None
        return exc.status_code, body, json.dumps(exc.body) if exc.body is not None else str(exc)
    except anthropic.APIConnectionError as exc:
        return 599, None, f"{type(exc).__name__}: {exc}"
    body = to_openai(message.to_dict(), alias)
    return 200, body, json.dumps(body)
