"""Multi-protocol request context decomposition into typed segments."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from minion_xray.analyzer.tokenizer import estimate_tokens
from minion_xray.models import ContextSegment, ProtocolKind, SegmentKind

_TARGET_KEYS = (
    "path",
    "file_path",
    "filepath",
    "file",
    "filename",
    "target_file",
    "test_path",
    "dir",
    "directory",
    "command",
    "cmd",
    "query",
    "url",
    "pattern",
    "name",
)
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{4,}"), "sk-****"),
    (re.compile(r"(?i)Bearer\s+[A-Za-z0-9._\-]+"), "Bearer ****"),
    (re.compile(r"(?i)(api[_-]?key\s*[:=]\s*[\"']?)[A-Za-z0-9_\-]{4,}"), r"\1****"),
)
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class _RawSegment:
    kind: SegmentKind
    label: str
    text: str


def _safe_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _to_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, bool | int | float):
        return str(content)
    if isinstance(content, list):
        return "\n".join(part for part in (_to_text(item) for item in content) if part)
    if isinstance(content, dict):
        if content.get("type") in {"image", "image_url", "input_image"}:
            return "[image]"
        if isinstance(content.get("text"), str):
            return content["text"]
        if isinstance(content.get("thinking"), str):
            return content["thinking"]
        for key in ("content", "output"):
            if key in content:
                return _to_text(content[key])
        return _safe_json(content)
    return str(content)


def _parse_args(raw_args: Any) -> Any:
    if isinstance(raw_args, str):
        try:
            return json.loads(raw_args)
        except json.JSONDecodeError:
            return raw_args
    return raw_args if raw_args is not None else {}


def _describe_tool_call(name: str | None, args: Any) -> str:
    tool_name = (name or "tool").strip() or "tool"
    parsed = _parse_args(args)
    target: str | None = None
    if isinstance(parsed, dict):
        for key in _TARGET_KEYS:
            value = parsed.get(key)
            if value is not None and str(value).strip():
                target = str(value).strip()
                break
    elif isinstance(parsed, str) and parsed.strip():
        target = parsed.strip()
    if not target:
        return tool_name
    return f"{tool_name}({_WHITESPACE.sub(' ', target)[:60]})"


def _redact_preview(text: str) -> str:
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    normalized = _WHITESPACE.sub(" ", redacted).strip()
    return normalized if len(normalized) <= 200 else normalized[:199].rstrip() + "…"


def _append_text(out: list[_RawSegment], kind: SegmentKind, label: str, text: str) -> None:
    if text.strip():
        out.append(_RawSegment(kind, label, text))


def _append_tool_call(
    out: list[_RawSegment], tool_call: Any, call_lookup: dict[str, tuple[str, Any]]
) -> None:
    if not isinstance(tool_call, dict):
        return
    function = tool_call.get("function")
    payload = function if isinstance(function, dict) else tool_call
    name = str(payload.get("name") or tool_call.get("name") or "tool")
    args = _parse_args(payload.get("arguments", tool_call.get("input", {})))
    call_id = tool_call.get("id") or tool_call.get("call_id")
    if isinstance(call_id, str) and call_id:
        call_lookup[call_id] = (name, args)
    out.append(
        _RawSegment("tool_call", _describe_tool_call(name, args), f"{name}\n{_safe_json(args)}")
    )


def _append_chat_message(
    out: list[_RawSegment], message: dict[str, Any], role: str, lookup: dict[str, tuple[str, Any]]
) -> None:
    content = message.get("content")
    if role == "assistant":
        _append_text(out, "assistant", "assistant_message", _to_text(content))
        tool_calls = message.get("tool_calls")
        if isinstance(tool_calls, list):
            for tool_call in tool_calls:
                _append_tool_call(out, tool_call, lookup)
        if isinstance(message.get("function_call"), dict):
            legacy = dict(message["function_call"])
            legacy.setdefault("id", f"legacy_{len(lookup)}")
            _append_tool_call(out, legacy, lookup)
        return
    if role in {"tool", "function"}:
        tool_name = message.get("name")
        args: Any = None
        call_id = message.get("tool_call_id")
        if isinstance(call_id, str) and call_id in lookup:
            tool_name, args = lookup[call_id]
        label = _describe_tool_call(str(tool_name) if tool_name else "tool_result", args)
        _append_text(out, "tool_result", label, _to_text(content))
        return
    label = "user_message" if role in {"user", ""} else f"{role}_message"
    _append_text(out, "user", label, _to_text(content))


def _finalize(out: list[_RawSegment], system_parts: list[str], tools: Any) -> list[_RawSegment]:
    if isinstance(tools, list | dict) and tools:
        out = [_RawSegment("tools", "tool_definitions", _safe_json(tools)), *out]
    system_text = "\n\n".join(part for part in system_parts if part.strip())
    if system_text.strip():
        out.insert(0, _RawSegment("system", "system_prompt", system_text))
    return out


def _extract_openai_chat(body: dict[str, Any]) -> list[_RawSegment]:
    out: list[_RawSegment] = []
    system_parts: list[str] = []
    lookup: dict[str, tuple[str, Any]] = {}
    messages = body.get("messages")
    if isinstance(messages, list):
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role", ""))
            if role in {"system", "developer"}:
                system_parts.append(_to_text(message.get("content")))
            else:
                _append_chat_message(out, message, role, lookup)
    return _finalize(out, system_parts, body.get("tools") or body.get("functions") or [])


def _append_responses_item(
    out: list[_RawSegment],
    item: dict[str, Any],
    system_parts: list[str],
    lookup: dict[str, tuple[str, Any]],
) -> None:
    item_type = str(item.get("type") or "")
    role = item.get("role")
    if item_type in {"function_call", "custom_tool_call"}:
        _append_tool_call(out, item, lookup)
        return
    if item_type in {"function_call_output", "custom_tool_call_output"}:
        call_id = item.get("call_id")
        tool_name: str | None = None
        args: Any = None
        if isinstance(call_id, str) and call_id in lookup:
            tool_name, args = lookup[call_id]
        label = _describe_tool_call(tool_name or str(item.get("name") or "tool_result"), args)
        _append_text(out, "tool_result", label, _to_text(item.get("output")))
        return
    if item_type in {"reasoning", "reasoning_summary"}:
        summary = item.get("summary") or item.get("content") or item.get("text")
        _append_text(out, "thinking", "reasoning", _to_text(summary))
        return
    text = _to_text(item.get("content", item.get("text", "")))
    role_value = str(role or "user")
    if role_value in {"system", "developer"}:
        system_parts.append(text)
    elif role_value == "assistant":
        _append_text(out, "assistant", "assistant_message", text)
    else:
        _append_text(out, "user", "user_message", text)


def _extract_openai_responses(body: dict[str, Any]) -> list[_RawSegment]:
    out: list[_RawSegment] = []
    system_parts: list[str] = []
    lookup: dict[str, tuple[str, Any]] = {}
    if body.get("instructions"):
        system_parts.append(_to_text(body["instructions"]))
    raw_input = body.get("input")
    if isinstance(raw_input, str):
        _append_text(out, "user", "user_message", raw_input)
    elif isinstance(raw_input, list):
        for item in raw_input:
            if isinstance(item, str):
                _append_text(out, "user", "user_message", item)
            elif isinstance(item, dict):
                _append_responses_item(out, item, system_parts, lookup)
    return _finalize(out, system_parts, body.get("tools") or [])


def _append_anthropic_block(
    out: list[_RawSegment], role: str, block: Any, lookup: dict[str, tuple[str, Any]]
) -> None:
    base_kind: SegmentKind = "assistant" if role == "assistant" else "user"
    base_label = "assistant_message" if role == "assistant" else "user_message"
    if not isinstance(block, dict):
        _append_text(out, base_kind, base_label, _to_text(block))
        return
    block_type = str(block.get("type") or "")
    if block_type == "text":
        _append_text(out, base_kind, base_label, _to_text(block.get("text", "")))
    elif block_type in {"thinking", "redacted_thinking"}:
        thinking = block.get("thinking") or block.get("text") or block.get("data") or ""
        _append_text(out, "thinking", "assistant_thinking", _to_text(thinking))
    elif block_type == "tool_use":
        name = str(block.get("name") or "tool")
        args = block.get("input", {})
        block_id = block.get("id")
        if isinstance(block_id, str) and block_id:
            lookup[block_id] = (name, args)
        out.append(
            _RawSegment("tool_call", _describe_tool_call(name, args), f"{name}\n{_safe_json(args)}")
        )
    elif block_type == "tool_result":
        block_id = block.get("tool_use_id")
        tool_name: str | None = None
        args: Any = None
        if isinstance(block_id, str) and block_id in lookup:
            tool_name, args = lookup[block_id]
        content_text = _to_text(block.get("content"))
        if block.get("is_error") and not content_text.strip():
            content_text = "tool_error"
        _append_text(
            out, "tool_result", _describe_tool_call(tool_name or "tool_result", args), content_text
        )
    else:
        _append_text(out, base_kind, base_label, _to_text(block))


def _extract_anthropic(body: dict[str, Any]) -> list[_RawSegment]:
    out: list[_RawSegment] = []
    lookup: dict[str, tuple[str, Any]] = {}
    messages = body.get("messages")
    if isinstance(messages, list):
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role", "user"))
            content = message.get("content")
            for block in content if isinstance(content, list) else [content]:
                _append_anthropic_block(out, role, block, lookup)
    system_text = _to_text(body.get("system")) if body.get("system") else ""
    return _finalize(out, [system_text], body.get("tools") or [])


def _extract_segments(protocol: ProtocolKind, body: dict[str, Any]) -> list[_RawSegment]:
    if protocol == "openai_chat":
        return _extract_openai_chat(body)
    if protocol == "openai_responses":
        return _extract_openai_responses(body)
    if protocol == "anthropic_messages":
        return _extract_anthropic(body)
    if "messages" in body:
        return _extract_openai_chat(body)
    return _extract_openai_responses(body) if "input" in body else []


def _allocate_tokens(weights: list[int], total: int) -> list[int]:
    weight_sum = sum(weights)
    if weight_sum <= 0:
        return [0] * len(weights)
    exact = [total * weight / weight_sum for weight in weights]
    floors = [int(value) for value in exact]
    remaining = total - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (exact[i] - floors[i], -i), reverse=True)
    for index in order[:remaining]:
        floors[index] += 1
    return floors


def parse_context_segments(
    protocol: ProtocolKind,
    request_body: dict[str, Any],
    total_input_tokens: int | None = None,
) -> list[ContextSegment]:
    """Split a raw request body into classified context segments."""

    body = request_body if isinstance(request_body, dict) else {}
    filtered = [raw for raw in _extract_segments(protocol, body) if raw.text.strip()]
    if not filtered:
        return []
    raw_tokens = [max(1, estimate_tokens(raw.text)) for raw in filtered]
    if total_input_tokens is not None and total_input_tokens > 0:
        estimates = _allocate_tokens(raw_tokens, total_input_tokens)
        denominator = total_input_tokens
    else:
        estimates = raw_tokens
        denominator = sum(raw_tokens)
    return [
        ContextSegment(
            kind=raw.kind,
            label=raw.label,
            chars=len(raw.text),
            estimated_tokens=tokens,
            share_ratio=min(1.0, max(0.0, tokens / denominator)),
            content_hash=hashlib.sha256(raw.text.encode("utf-8")).hexdigest()[:12],
            preview=_redact_preview(raw.text),
        )
        for raw, tokens in zip(filtered, estimates, strict=True)
    ]
