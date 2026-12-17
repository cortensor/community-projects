"""Prompt-cache bust attribution via canonical prefix longest-common-prefix diff."""

from __future__ import annotations

import json
from typing import Any

from minion_xray.analyzer.tokenizer import estimate_tokens
from minion_xray.models import CacheBustDiff, ProtocolKind

_SNIPPET_LEN = 240
_SNIPPET_BEFORE = 80


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _render(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return _canonical(value)


def _system_anchor(protocol: ProtocolKind, body: dict[str, Any]) -> str | None:
    if protocol == "anthropic_messages":
        raw = body.get("system")
        return _render(raw) if raw else None
    if protocol == "openai_responses":
        parts: list[str] = []
        if body.get("instructions"):
            parts.append(_render(body["instructions"]))
        raw_input = body.get("input")
        if isinstance(raw_input, list):
            for item in raw_input:
                if isinstance(item, dict) and item.get("role") in {"system", "developer"}:
                    parts.append(_render(item.get("content", item.get("text", ""))))
        text = "\n".join(part for part in parts if part)
        return text or None
    parts = [_render(body["system"])] if body.get("system") else []
    raw_messages = body.get("messages")
    if isinstance(raw_messages, list):
        for message in raw_messages:
            if isinstance(message, dict) and message.get("role") in {"system", "developer"}:
                parts.append(_render(message.get("content")))
    text = "\n".join(part for part in parts if part)
    return text or None


def _tool_sections(body: dict[str, Any]) -> list[tuple[str, str]]:
    raw_tools = body.get("tools")
    if raw_tools is None:
        raw_tools = body.get("functions")
    if isinstance(raw_tools, dict):
        raw_tools = [raw_tools]
    sections: list[tuple[str, str]] = []
    if isinstance(raw_tools, list):
        for index, tool in enumerate(raw_tools):
            text = _canonical(tool)
            if text:
                sections.append((f"tools[{index}]", text))
    return sections


def _message_sections(protocol: ProtocolKind, body: dict[str, Any]) -> list[tuple[str, str]]:
    raw_messages = body.get("input") if protocol == "openai_responses" else body.get("messages")
    if not isinstance(raw_messages, list):
        if isinstance(raw_messages, str) and raw_messages:
            return [("messages[0]", raw_messages)]
        return []
    sections: list[tuple[str, str]] = []
    for index, message in enumerate(raw_messages):
        if (
            protocol != "anthropic_messages"
            and isinstance(message, dict)
            and message.get("role") in {"system", "developer"}
        ):
            continue
        text = _render(message)
        if text:
            sections.append((f"messages[{index}]", text))
    return sections


def canonicalize_request_sections(
    protocol: ProtocolKind, request_body: dict[str, Any]
) -> list[tuple[str, str]]:
    """Normalize a request body into ordered, stable content sections."""

    body = request_body if isinstance(request_body, dict) else {}
    sections: list[tuple[str, str]] = []
    system = _system_anchor(protocol, body)
    if system:
        sections.append(("system", system))
    sections.extend(_tool_sections(body))
    sections.extend(_message_sections(protocol, body))
    return sections


def _join_sections(sections: list[tuple[str, str]]) -> tuple[str, list[tuple[int, int, str]]]:
    chunks: list[str] = []
    spans: list[tuple[int, int, str]] = []
    cursor = 0
    for label, text in sections:
        chunks.append(text)
        spans.append((cursor, cursor + len(text), label))
        cursor += len(text)
    return "".join(chunks), spans


def _longest_common_prefix(prev_text: str, curr_text: str) -> int:
    low = 0
    high = min(len(prev_text), len(curr_text))
    while low < high:
        mid = (low + high + 1) // 2
        if prev_text[:mid] == curr_text[:mid]:
            low = mid
        else:
            high = mid - 1
    return low


def _section_at(spans: list[tuple[int, int, str]], offset: int) -> str:
    for start, end, label in spans:
        if start <= offset < end:
            return label
    return spans[-1][2] if spans else "messages[0]"


def _snippet(text: str, offset: int) -> str:
    start = max(0, offset - _SNIPPET_BEFORE)
    return text[start : start + _SNIPPET_LEN]


def _estimate_wasted(prev_text: str, lcp: int, prev_input_tokens: int) -> int:
    raw_suffix = estimate_tokens(prev_text[lcp:])
    if raw_suffix <= 0:
        return 0
    raw_prev = estimate_tokens(prev_text)
    if prev_input_tokens > 0 and raw_prev > 0:
        scaled = round(raw_suffix * prev_input_tokens / raw_prev)
        return max(1, scaled) if raw_suffix > 0 else 0
    return raw_suffix


def compute_cache_bust_diff(
    protocol: ProtocolKind,
    prev_request: dict[str, Any],
    curr_request: dict[str, Any],
    *,
    call_index: int,
    prev_call_index: int,
    prev_cache_hit_ratio: float,
    curr_cache_hit_ratio: float,
    prev_input_tokens: int = 0,
) -> CacheBustDiff | None:
    """Return a diff when a previously sent prefix was altered, else ``None``."""

    prev_text, prev_spans = _join_sections(canonicalize_request_sections(protocol, prev_request))
    curr_text, _ = _join_sections(canonicalize_request_sections(protocol, curr_request))
    if not prev_text or not curr_text:
        return None
    lcp = _longest_common_prefix(prev_text, curr_text)
    if lcp >= min(len(prev_text), len(curr_text)):
        return None
    return CacheBustDiff(
        call_index=call_index,
        prev_call_index=prev_call_index,
        prev_cache_hit_ratio=max(0.0, min(1.0, prev_cache_hit_ratio)),
        curr_cache_hit_ratio=max(0.0, min(1.0, curr_cache_hit_ratio)),
        lcp_char_offset=lcp,
        divergence_section=_section_at(prev_spans, lcp),
        prev_snippet=_snippet(prev_text, lcp)[:_SNIPPET_LEN],
        curr_snippet=_snippet(curr_text, lcp)[:_SNIPPET_LEN],
        estimated_wasted_tokens=_estimate_wasted(prev_text, lcp, prev_input_tokens),
    )
