"""Transparent LLM proxy, provider routing and trace capture."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from minion_xray.analyzer import (
    analyze_run_findings,
    compute_cache_bust_diff,
    estimate_cost_usd,
    estimate_tokens,
    parse_context_segments,
)
from minion_xray.models import (
    PROVIDER_PRESETS,
    ContextSegment,
    LLMCallRecord,
    ProtocolKind,
    WSEvent,
    WSEventType,
)
from minion_xray.proxy.redact import (
    mask_secret,
    redact_headers,
    redact_json_payload,
    redact_text_secrets,
)
from minion_xray.proxy.sse_parser import (
    ParsedLLMUsage,
    SSEAccumulator,
    SSEParseSummary,
    UsageSource,
)
from minion_xray.storage.db import TraceStore

API_ROOTS = {"v1", "chat", "responses", "messages", "api", "models", "completions"}
LLM_PROTOCOLS = {"openai_chat", "openai_responses", "anthropic_messages"}
EventSink = Callable[[WSEvent], None]
RunIdGetter = Callable[[], str | None]


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class ProxyRouteRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._routes: dict[str, str] = {}
        self._no_include_usage: set[str] = set()

    @classmethod
    def from_presets(cls) -> ProxyRouteRegistry:
        registry = cls()
        for preset_id, info in PROVIDER_PRESETS.items():
            registry.register(preset_id, info.upstream_base_url)
        return registry

    def register(self, route_id: str, upstream_base_url: str) -> None:
        with self._lock:
            self._routes[route_id] = upstream_base_url

    def get_upstream(self, route_id: str) -> str | None:
        with self._lock:
            return self._routes.get(route_id)

    def list_routes(self) -> dict[str, str]:
        with self._lock:
            return dict(self._routes)

    def mark_include_usage_unsupported(self, upstream_base_url: str) -> None:
        with self._lock:
            self._no_include_usage.add(upstream_base_url.rstrip("/"))

    def supports_include_usage(self, upstream_base_url: str) -> bool:
        with self._lock:
            return upstream_base_url.rstrip("/") not in self._no_include_usage


def detect_protocol(upstream_path: str, body: dict[str, Any] | None) -> ProtocolKind:
    clean = upstream_path.split("?", 1)[0].lower().rstrip("/")
    if clean == "chat/completions" or clean.endswith("/chat/completions"):
        return "openai_chat"
    if clean == "responses" or clean.endswith("/responses"):
        return "openai_responses"
    if clean == "messages" or clean.endswith("/messages"):
        return "anthropic_messages"
    if isinstance(body, dict):
        if "messages" in body:
            markers = {"system", "anthropic_version", "anthropic_beta"}
            return "anthropic_messages" if markers & body.keys() else "openai_chat"
        if "input" in body and ("model" in body or "stream" in body):
            return "openai_responses"
    return "unknown"


@dataclass(slots=True)
class CallContext:
    store: TraceStore
    run_id: str
    call_id: str
    call_index: int
    protocol: ProtocolKind
    request_body: dict[str, Any] | None
    started_monotonic: float
    ts: str
    emit_event: EventSink | None
    finalized: bool = False


def emit_started(ctx: CallContext) -> None:
    if ctx.emit_event is None:
        return
    body = ctx.request_body if isinstance(ctx.request_body, dict) else {}
    payload = {
        "call_id": ctx.call_id,
        "call_index": ctx.call_index,
        "model": str(body.get("model") or ""),
        "protocol": ctx.protocol,
    }
    event = WSEvent(
        type=WSEventType.PROXY_CALL_STARTED,
        ts=utc_now_iso(),
        run_id=ctx.run_id,
        payload=payload,
    )
    ctx.emit_event(event)


def _compute_usage(
    summary: SSEParseSummary, base_segments: list[ContextSegment], body: dict[str, Any]
) -> tuple[int, int, int, UsageSource]:
    if summary.usage_source == "provider":
        input_tokens = max(0, summary.input_tokens or 0)
        output_tokens = max(0, summary.output_tokens or 0)
        cached = max(0, min(input_tokens, summary.cached_input_tokens))
        return input_tokens, output_tokens, cached, "provider"
    if base_segments:
        input_tokens = max(0, sum(segment.estimated_tokens for segment in base_segments))
    else:
        raw = json.dumps(body, ensure_ascii=False, default=str) if body else ""
        input_tokens = estimate_tokens(raw) if raw else 0
    output_tokens = estimate_tokens(summary.assistant_text) if summary.assistant_text else 0
    return input_tokens, output_tokens, 0, "estimated"


def _find_cache_diff(ctx: CallContext, redacted_body: dict[str, Any], ratio: float) -> Any:
    last = ctx.store.get_last_call_raw(ctx.run_id)
    if last is None or not redacted_body:
        return None
    prev_record, prev_body = last
    if prev_body is None:
        return None
    return compute_cache_bust_diff(
        ctx.protocol,
        prev_body,
        redacted_body,
        call_index=ctx.call_index,
        prev_call_index=prev_record.call_index,
        prev_cache_hit_ratio=prev_record.cache_hit_ratio,
        curr_cache_hit_ratio=ratio,
        prev_input_tokens=prev_record.input_tokens,
    )


def _build_record(
    ctx: CallContext,
    summary: SSEParseSummary,
    status_code: int,
    usage: tuple[int, int, int, UsageSource],
    ratio: float,
    segments: list[ContextSegment],
    cache_diff: Any,
    model: str,
) -> LLMCallRecord:
    input_tokens, output_tokens, cached, usage_source = usage
    latency_ms = max(0, int((time.monotonic() - ctx.started_monotonic) * 1000))
    return LLMCallRecord(
        call_id=ctx.call_id,
        run_id=ctx.run_id,
        call_index=ctx.call_index,
        ts=ctx.ts,
        protocol=ctx.protocol,
        model=model,
        latency_ms=latency_ms,
        ttft_ms=summary.ttft_ms,
        status_code=status_code,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached,
        cache_hit_ratio=ratio,
        usage_source=usage_source,
        estimated_cost_usd=estimate_cost_usd(model, input_tokens, output_tokens, cached),
        segments=segments,
        cache_diff=cache_diff,
        tool_calls=list(summary.tool_calls),
    )


def _emit_completed(ctx: CallContext, record: LLMCallRecord, findings: list[Any]) -> None:
    if ctx.emit_event is None:
        return
    completed = WSEvent(
        type=WSEventType.PROXY_CALL_COMPLETED,
        ts=utc_now_iso(),
        run_id=ctx.run_id,
        payload=record.model_dump(mode="json"),
    )
    ctx.emit_event(completed)
    updated = WSEvent(
        type=WSEventType.ANALYZER_FINDINGS_UPDATED,
        ts=utc_now_iso(),
        run_id=ctx.run_id,
        payload={"findings": [item.model_dump(mode="json") for item in findings]},
    )
    ctx.emit_event(updated)


def _insert_with_index_retry(
    ctx: CallContext,
    summary: SSEParseSummary,
    status_code: int,
    usage: tuple[int, int, int, UsageSource],
    ratio: float,
    segments: list[ContextSegment],
    redacted_body: dict[str, Any],
    raw_request_json: str | None,
    model: str,
) -> LLMCallRecord:
    for attempt in range(4):
        cache_diff = _find_cache_diff(ctx, redacted_body, ratio)
        record = _build_record(ctx, summary, status_code, usage, ratio, segments, cache_diff, model)
        try:
            ctx.store.insert_call(record, raw_request_json)
            return record
        except sqlite3.IntegrityError:
            if attempt == 3:
                raise
            ctx.call_index = ctx.store.get_next_call_index(ctx.run_id)
    raise RuntimeError("unreachable call insert retry")


def finalize_call(ctx: CallContext, summary: SSEParseSummary, status_code: int) -> None:
    if ctx.finalized:
        return
    ctx.finalized = True
    body = ctx.request_body if isinstance(ctx.request_body, dict) else {}
    base_segments = parse_context_segments(ctx.protocol, body)
    usage = _compute_usage(summary, base_segments, body)
    input_tokens, _, cached, _ = usage
    segments = (
        parse_context_segments(ctx.protocol, body, total_input_tokens=input_tokens)
        if input_tokens > 0
        else base_segments
    )
    ratio = min(1.0, max(0.0, round(cached / input_tokens, 6))) if input_tokens > 0 else 0.0
    redacted_body = redact_json_payload(body)
    raw_request_json = json.dumps(redacted_body, ensure_ascii=False) if body else None
    model = summary.model or str(body.get("model") or "") or "unknown"
    record = _insert_with_index_retry(
        ctx, summary, status_code, usage, ratio, segments, redacted_body, raw_request_json, model
    )
    findings = analyze_run_findings(ctx.run_id, ctx.store.get_calls_for_run(ctx.run_id))
    ctx.store.replace_findings(ctx.run_id, findings)
    _emit_completed(ctx, record, findings)


def finalize_stream(ctx: CallContext | None, acc: SSEAccumulator, status: int) -> None:
    if ctx is not None:
        finalize_call(ctx, acc.finish(), status)


from minion_xray.proxy.routes import create_proxy_router  # noqa: E402

__all__ = [
    "API_ROOTS",
    "LLM_PROTOCOLS",
    "ParsedLLMUsage",
    "ProxyRouteRegistry",
    "SSEAccumulator",
    "SSEParseSummary",
    "create_proxy_router",
    "detect_protocol",
    "mask_secret",
    "redact_headers",
    "redact_json_payload",
    "redact_text_secrets",
]
