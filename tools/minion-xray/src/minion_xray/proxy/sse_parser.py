"""Incremental SSE and non-stream JSON parsers for OpenAI and Anthropic responses."""

from __future__ import annotations

import codecs
import json
import time
from dataclasses import dataclass
from typing import Any, Literal

from minion_xray.models import ProtocolKind

UsageSource = Literal["provider", "estimated"]


@dataclass(frozen=True, slots=True)
class ParsedLLMUsage:
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int = 0
    usage_source: UsageSource = "estimated"


@dataclass(frozen=True, slots=True)
class SSEParseSummary:
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int
    usage_source: UsageSource
    tool_calls: list[str]
    assistant_text: str
    ttft_ms: int | None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


class SSEAccumulator:
    def __init__(self, protocol: ProtocolKind, started_monotonic: float) -> None:
        self.protocol = protocol
        self._started = started_monotonic
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._buffer = ""
        self._event_name: str | None = None
        self._data_lines: list[str] = []
        self._model: str | None = None
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._cached_input_tokens = 0
        self._provider_usage = False
        self._tool_names: dict[str, str] = {}
        self._assistant_parts: list[str] = []
        self._ttft_ms: int | None = None

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        self._buffer += self._decoder.decode(chunk, final=False)
        self._drain_lines(final=False)

    def feed_json_response(self, body: bytes) -> None:
        text = body.decode("utf-8", errors="replace").strip()
        if not text:
            return
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return
        if isinstance(payload, dict):
            self._handle_event(payload, None)

    def finish(self) -> SSEParseSummary:
        tail = self._decoder.decode(b"", final=True)
        if tail:
            self._buffer += tail
        self._drain_lines(final=True)
        return SSEParseSummary(
            model=self._model,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cached_input_tokens=self._cached_input_tokens,
            usage_source="provider" if self._provider_usage else "estimated",
            tool_calls=list(self._tool_names.values()),
            assistant_text="".join(self._assistant_parts),
            ttft_ms=self._ttft_ms,
        )

    def _mark_first_activity(self) -> None:
        if self._ttft_ms is None:
            elapsed = (time.monotonic() - self._started) * 1000.0
            self._ttft_ms = max(0, int(elapsed))

    def _drain_lines(self, *, final: bool) -> None:
        while True:
            newline = self._buffer.find("\n")
            if newline < 0:
                break
            line = self._buffer[:newline].removesuffix("\r")
            self._buffer = self._buffer[newline + 1 :]
            self._process_line(line)
        if final:
            if self._buffer:
                line = self._buffer.removesuffix("\r")
                self._buffer = ""
                self._process_line(line)
            self._dispatch_event()

    def _process_line(self, line: str) -> None:
        if line == "":
            self._dispatch_event()
            return
        if line.startswith(":"):
            return
        if line.startswith("data:"):
            value = line[5:]
            self._data_lines.append(value[1:] if value.startswith(" ") else value)
            return
        if line.startswith("event:"):
            self._event_name = line[6:].strip() or None

    def _dispatch_event(self) -> None:
        event_name = self._event_name
        self._event_name = None
        if not self._data_lines:
            return
        raw = "\n".join(self._data_lines)
        self._data_lines.clear()
        stripped = raw.strip()
        if not stripped or stripped == "[DONE]":
            return
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return
        if isinstance(payload, dict):
            self._handle_event(payload, event_name)

    def _handle_event(self, data: dict[str, Any], event_name: str | None) -> None:
        if self.protocol == "openai_chat":
            self._handle_openai_chat(data)
        elif self.protocol == "openai_responses":
            self._handle_openai_responses(data, event_name)
        elif self.protocol == "anthropic_messages":
            self._handle_anthropic(data)
        else:
            self._handle_unknown(data, event_name)

    def _handle_unknown(self, data: dict[str, Any], event_name: str | None) -> None:
        kind = str(data.get("type") or "")
        if "choices" in data:
            self._handle_openai_chat(data)
        elif kind.startswith("message_") or "content_block" in kind:
            self._handle_anthropic(data)
        elif "response" in data or kind.startswith("response."):
            self._handle_openai_responses(data, event_name)

    def _set_model(self, value: Any) -> None:
        if isinstance(value, str) and value.strip():
            self._model = value.strip()

    def _append_text(self, value: Any) -> None:
        if isinstance(value, str) and value:
            self._assistant_parts.append(value)
            self._mark_first_activity()

    def _record_tool(self, key: str, name: Any) -> None:
        if isinstance(name, str) and name.strip():
            self._tool_names.setdefault(key, name.strip())

    def _set_provider_counts(
        self, input_tokens: int | None, output_tokens: int | None, cached_tokens: int | None
    ) -> None:
        if input_tokens is not None:
            self._input_tokens = max(0, input_tokens)
        if output_tokens is not None:
            self._output_tokens = max(0, output_tokens)
        if cached_tokens is not None:
            self._cached_input_tokens = max(0, cached_tokens)
        if input_tokens is not None or output_tokens is not None or cached_tokens is not None:
            self._provider_usage = True

    def _apply_openai_chat_usage(self, usage: dict[str, Any]) -> None:
        details = usage.get("prompt_tokens_details")
        cached = _as_int(details.get("cached_tokens")) if isinstance(details, dict) else None
        if cached is None:
            cached = _as_int(usage.get("prompt_cache_hit_tokens"))
        self._set_provider_counts(
            _as_int(usage.get("prompt_tokens")), _as_int(usage.get("completion_tokens")), cached
        )

    def _handle_openai_chat(self, data: dict[str, Any]) -> None:
        self._set_model(data.get("model"))
        if isinstance(data.get("usage"), dict):
            self._apply_openai_chat_usage(data["usage"])
        choices = data.get("choices")
        for choice in choices if isinstance(choices, list) else []:
            if not isinstance(choice, dict):
                continue
            payload = choice.get("delta")
            if not isinstance(payload, dict):
                payload = choice.get("message")
            if isinstance(payload, dict):
                self._handle_chat_message(payload)

    def _handle_chat_message(self, payload: dict[str, Any]) -> None:
        content = payload.get("content")
        if isinstance(content, str):
            self._append_text(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    self._append_text(part.get("text"))
        tool_calls = payload.get("tool_calls")
        for position, call in enumerate(tool_calls if isinstance(tool_calls, list) else []):
            if not isinstance(call, dict):
                continue
            self._mark_first_activity()
            source = call.get("function") if isinstance(call.get("function"), dict) else call
            self._record_tool(f"chat:{call.get('index', position)}", source.get("name"))
        legacy = payload.get("function_call")
        if isinstance(legacy, dict):
            self._mark_first_activity()
            self._record_tool("chat:0", legacy.get("name"))

    def _apply_responses_usage(self, usage: dict[str, Any]) -> None:
        details = usage.get("input_tokens_details")
        cached = _as_int(details.get("cached_tokens")) if isinstance(details, dict) else None
        self._set_provider_counts(
            _as_int(usage.get("input_tokens")), _as_int(usage.get("output_tokens")), cached
        )

    def _extract_responses_item(self, item: Any, *, extract_text: bool) -> None:
        if not isinstance(item, dict):
            return
        item_type = str(item.get("type") or "")
        if item_type in {"function_call", "custom_tool_call"}:
            self._mark_first_activity()
            raw_key = (
                item.get("id") or item.get("call_id") or item.get("name") or len(self._tool_names)
            )
            self._record_tool(f"resp:{raw_key}", item.get("name"))
        if not extract_text:
            return
        if item_type == "message":
            for part in item.get("content") or []:
                if isinstance(part, dict):
                    self._append_text(part.get("text"))
                    self._append_text(part.get("refusal"))
        elif isinstance(item.get("text"), str):
            self._append_text(item["text"])

    def _extract_responses_output(self, output: Any, *, extract_text: bool) -> None:
        if isinstance(output, list):
            for item in output:
                self._extract_responses_item(item, extract_text=extract_text)

    def _handle_openai_responses(self, data: dict[str, Any], event_name: str | None) -> None:
        kind = str(data.get("type") or event_name or "")
        response = data.get("response")
        if isinstance(response, dict):
            self._set_model(response.get("model"))
            usage = response.get("usage")
            if isinstance(usage, dict):
                self._apply_responses_usage(usage)
            self._extract_responses_output(
                response.get("output"), extract_text=not self._assistant_parts
            )
        else:
            self._set_model(data.get("model"))
            usage = data.get("usage")
            if isinstance(usage, dict):
                self._apply_responses_usage(usage)
            self._extract_responses_output(data.get("output"), extract_text=True)
        if kind in {"response.output_text.delta", "response.refusal.delta"}:
            self._append_text(data.get("delta"))
        elif kind == "response.output_text.done" and not self._assistant_parts:
            self._append_text(data.get("text"))
        elif kind in {"response.output_item.added", "response.output_item.done"}:
            extract = kind.endswith(".done") and not self._assistant_parts
            self._extract_responses_item(data.get("item"), extract_text=extract)
        elif kind in {
            "response.function_call_arguments.delta",
            "response.custom_tool_call_input.delta",
        } and data.get("delta"):
            self._mark_first_activity()

    def _apply_anthropic_usage(self, usage: dict[str, Any]) -> None:
        direct = _as_int(usage.get("input_tokens"))
        cache_read = _as_int(usage.get("cache_read_input_tokens")) or 0
        cache_write = _as_int(usage.get("cache_creation_input_tokens")) or 0
        if direct is not None or cache_read or cache_write:
            self._set_provider_counts((direct or 0) + cache_read + cache_write, None, cache_read)
        output = _as_int(usage.get("output_tokens"))
        if output is not None:
            self._set_provider_counts(None, output, None)

    def _append_anthropic_block(self, index: Any, block: Any) -> None:
        if not isinstance(block, dict):
            return
        block_type = block.get("type")
        if block_type == "tool_use":
            self._mark_first_activity()
            key = block.get("id") or index
            self._record_tool(f"anthropic:{key}", block.get("name"))
        elif block_type == "text":
            self._append_text(block.get("text"))

    def _handle_anthropic(self, data: dict[str, Any]) -> None:
        kind = str(data.get("type") or "")
        if kind == "message_start":
            message = data.get("message")
            if isinstance(message, dict):
                self._set_model(message.get("model"))
                if isinstance(message.get("usage"), dict):
                    self._apply_anthropic_usage(message["usage"])
        elif kind == "message_delta":
            if isinstance(data.get("usage"), dict):
                self._apply_anthropic_usage(data["usage"])
        elif kind == "content_block_start":
            self._append_anthropic_block(data.get("index", 0), data.get("content_block"))
        elif kind == "content_block_delta":
            delta = data.get("delta")
            if isinstance(delta, dict):
                if isinstance(delta.get("text"), str):
                    self._append_text(delta["text"])
                elif delta.get("partial_json"):
                    self._mark_first_activity()
        elif kind in {"", "message"}:
            self._set_model(data.get("model"))
            if isinstance(data.get("usage"), dict):
                self._apply_anthropic_usage(data["usage"])
            for index, block in enumerate(data.get("content") or []):
                self._append_anthropic_block(index, block)
