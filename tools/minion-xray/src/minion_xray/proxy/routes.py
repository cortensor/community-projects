"""Transparent streaming LLM proxy routes with usage injection and trace capture."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from minion_xray.models import ProtocolKind
from minion_xray.proxy import (
    API_ROOTS,
    LLM_PROTOCOLS,
    CallContext,
    EventSink,
    ProxyRouteRegistry,
    RunIdGetter,
    detect_protocol,
    emit_started,
    finalize_call,
    finalize_stream,
    utc_now_iso,
)
from minion_xray.proxy.sse_parser import SSEAccumulator
from minion_xray.storage.db import TraceStore

_PROXY_METHODS = ["POST", "GET", "PUT", "DELETE", "PATCH"]
_REQUEST_DROP = {
    "host",
    "content-length",
    "transfer-encoding",
    "connection",
    "keep-alive",
    "accept-encoding",
    "proxy-connection",
    "te",
    "trailer",
    "upgrade",
    "x-minion-xray-run-id",
    "x-xray-run-id",
}
_RESPONSE_DROP = {
    "content-length",
    "transfer-encoding",
    "connection",
    "keep-alive",
    "content-encoding",
    "proxy-connection",
    "te",
    "trailer",
    "upgrade",
}
_HTTP_TIMEOUT = httpx.Timeout(connect=30.0, read=None, write=60.0, pool=30.0)


@dataclass(frozen=True, slots=True)
class _ProxyRuntime:
    store: TraceStore
    registry: ProxyRouteRegistry
    emit_event: EventSink | None
    http_client: httpx.AsyncClient | None
    default_run_id_getter: RunIdGetter | None


def _join_upstream_url(base_url: str, upstream_path: str, query: str) -> str:
    base = base_url.rstrip("/")
    path = upstream_path.lstrip("/")
    if base.endswith("/v1") and path.startswith("v1/"):
        path = path[3:]
    elif base.endswith("/v1") and path == "v1":
        path = ""
    if path and (
        base.endswith(f"/{path}") or (path.startswith("v1/") and base.endswith(f"/{path[3:]}"))
    ):
        path = ""
    url = f"{base}/{path}" if path else base
    return f"{url}?{query}" if query else url


def _is_opencode_ai_upstream(route_id: str, upstream_base: str) -> bool:
    if route_id == "opencode_go":
        return True
    target = upstream_base if "://" in upstream_base else f"https://{upstream_base}"
    host = (urlparse(target).hostname or "").lower()
    return host == "opencode.ai" or host.endswith(".opencode.ai")


def _filter_headers(headers: httpx.Headers, drop: set[str]) -> dict[str, str]:
    return {key: value for key, value in headers.items() if key.lower() not in drop}


def _build_upstream_headers(request: Request) -> dict[str, str]:
    headers = _filter_headers(request.headers, _REQUEST_DROP)
    headers["accept-encoding"] = "identity"
    return headers


def _split_route_path(store: TraceStore, rest: str) -> tuple[str | None, str]:
    first, _, tail = rest.partition("/")
    if not first:
        return None, ""
    known = first.startswith(("run_", "demo-", "doctor-", "diagnostics-")) or (
        first not in API_ROOTS and store.run_exists(first)
    )
    return (first, tail.lstrip("/")) if known else (None, rest.lstrip("/"))


def _ensure_run(store: TraceStore, run_id: str) -> str:
    if not store.run_exists(run_id):
        try:
            store.create_run(title="Proxy Session", run_id=run_id, source="live")
        except sqlite3.IntegrityError:
            if not store.run_exists(run_id):
                raise
    return run_id


def _resolve_run_id(store: TraceStore, request: Request, getter: RunIdGetter | None) -> str:
    header = request.headers.get("x-minion-xray-run-id") or request.headers.get("x-xray-run-id")
    candidate = (header or "").strip()
    if not candidate and getter is not None:
        candidate = (getter() or "").strip()
    if candidate:
        return _ensure_run(store, candidate)
    return store.create_run(title="Proxy Session", source="live").run_id


def _decode_json_body(raw: bytes) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _prepare_body(
    raw_body: bytes,
    body: dict[str, Any] | None,
    protocol: ProtocolKind,
    registry: ProxyRouteRegistry,
    upstream_base: str,
) -> tuple[bytes | None, bool]:
    if not raw_body:
        return None, False
    is_chat = protocol == "openai_chat" and isinstance(body, dict)
    if not is_chat or body.get("stream") is not True:
        return raw_body, False
    if not registry.supports_include_usage(upstream_base):
        if "stream_options" not in body:
            return raw_body, False
        stripped = {k: v for k, v in body.items() if k != "stream_options"}
        return json.dumps(stripped, ensure_ascii=False).encode("utf-8"), False
    existing = body.get("stream_options")
    options = existing if isinstance(existing, dict) else {}
    if options.get("include_usage") is True:
        return raw_body, False
    modified = {**body, "stream_options": {**options, "include_usage": True}}
    return json.dumps(modified, ensure_ascii=False).encode("utf-8"), True


async def _send_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None,
    send_content: bytes | None,
    injected: bool,
    registry: ProxyRouteRegistry,
    upstream_base: str,
) -> httpx.Response:
    for _ in range(2):
        request = client.build_request(method, url, headers=headers, content=send_content)
        response = await client.send(request, stream=True)
        if response.status_code == 400 and injected:
            await response.aread()
            await response.aclose()
            registry.mark_include_usage_unsupported(upstream_base)
            injected = False
            stripped = {k: v for k, v in (body or {}).items() if k != "stream_options"}
            send_content = json.dumps(stripped, ensure_ascii=False).encode("utf-8")
            continue
        return response
    raise RuntimeError("unreachable retry state")


def _create_call_context(
    runtime: _ProxyRuntime,
    request: Request,
    path_run_id: str | None,
    body_dict: dict[str, Any] | None,
    protocol: ProtocolKind,
    started: float,
) -> CallContext | None:
    if protocol not in LLM_PROTOCOLS:
        return None
    if path_run_id is not None and path_run_id.startswith(("doctor-", "diagnostics-")):
        return None
    if path_run_id is not None:
        run_id = _ensure_run(runtime.store, path_run_id)
    else:
        run_id = _resolve_run_id(runtime.store, request, runtime.default_run_id_getter)
    ctx = CallContext(
        store=runtime.store,
        run_id=run_id,
        call_id=f"call_{uuid.uuid4().hex[:12]}",
        call_index=runtime.store.get_next_call_index(run_id),
        protocol=protocol,
        request_body=body_dict,
        started_monotonic=started,
        ts=utc_now_iso(),
        emit_event=runtime.emit_event,
    )
    emit_started(ctx)
    return ctx


def _streaming_response(
    ctx: CallContext | None,
    accumulator: SSEAccumulator,
    upstream_response: httpx.Response,
    client: httpx.AsyncClient,
    owned_client: bool,
) -> StreamingResponse:
    async def _stream_body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream_response.aiter_bytes():
                if chunk:
                    accumulator.feed(chunk)
                    yield chunk
        finally:
            await upstream_response.aclose()
            if owned_client:
                await client.aclose()
            finalize_stream(ctx, accumulator, upstream_response.status_code)

    return StreamingResponse(
        _stream_body(),
        status_code=upstream_response.status_code,
        headers=_filter_headers(upstream_response.headers, _RESPONSE_DROP),
    )


async def _nonstream_response(
    ctx: CallContext | None,
    accumulator: SSEAccumulator,
    response: httpx.Response,
) -> Response:
    content = await response.aread()
    if ctx is not None:
        accumulator.feed_json_response(content)
        finalize_call(ctx, accumulator.finish(), response.status_code)
    return Response(
        content=content,
        status_code=response.status_code,
        headers=_filter_headers(response.headers, _RESPONSE_DROP),
    )


async def _handle_upstream_response(
    ctx: CallContext | None,
    accumulator: SSEAccumulator,
    response: httpx.Response,
    body_dict: dict[str, Any] | None,
    client: httpx.AsyncClient,
    owned_client: bool,
) -> Response:
    content_type = response.headers.get("content-type", "").lower()
    wants_stream = isinstance(body_dict, dict) and body_dict.get("stream") is True
    is_sse = "text/event-stream" in content_type or (
        wants_stream and response.status_code == 200 and "json" not in content_type
    )
    if is_sse:
        return _streaming_response(ctx, accumulator, response, client, owned_client)
    return await _nonstream_response(ctx, accumulator, response)


def _upstream_error(
    ctx: CallContext | None, accumulator: SSEAccumulator, exc: httpx.HTTPError
) -> JSONResponse:
    finalize_stream(ctx, accumulator, 502)
    return JSONResponse(status_code=502, content={"detail": f"Upstream failed: {exc}"})


async def _forward_request(
    request: Request, route_id: str, rest: str, runtime: _ProxyRuntime
) -> Response:
    upstream_base = runtime.registry.get_upstream(route_id)
    if upstream_base is None:
        return JSONResponse(status_code=404, content={"detail": f"Unknown route: {route_id}"})
    started = time.monotonic()
    raw_body = await request.body()
    body_dict = _decode_json_body(raw_body)
    path_run_id, upstream_path = _split_route_path(runtime.store, rest)
    protocol = detect_protocol(upstream_path, body_dict)
    ctx = _create_call_context(runtime, request, path_run_id, body_dict, protocol, started)
    url = _join_upstream_url(upstream_base, upstream_path, request.url.query)
    headers = _build_upstream_headers(request)
    if _is_opencode_ai_upstream(route_id, upstream_base) and not any(
        key.lower() == "x-opencode-session" for key in headers
    ):
        session_tag = ctx.run_id if ctx is not None else (path_run_id or "minion_xray")
        headers["x-opencode-session"] = f"ses_{session_tag}"
    send_content, injected = _prepare_body(
        raw_body, body_dict, protocol, runtime.registry, upstream_base
    )
    owned_client = runtime.http_client is None
    client = runtime.http_client or httpx.AsyncClient(timeout=_HTTP_TIMEOUT)
    accumulator = SSEAccumulator(protocol, started)
    response: httpx.Response | None = None
    handed_off = False
    try:
        try:
            response = await _send_with_retry(
                client,
                request.method,
                url,
                headers,
                body_dict,
                send_content,
                injected,
                runtime.registry,
                upstream_base,
            )
        except httpx.HTTPError as exc:
            return _upstream_error(ctx, accumulator, exc)
        relayed = await _handle_upstream_response(
            ctx, accumulator, response, body_dict, client, owned_client
        )
        handed_off = isinstance(relayed, StreamingResponse)
        return relayed
    finally:
        if not handed_off and response is not None and not response.is_closed:
            await response.aclose()
        if not handed_off and owned_client:
            await client.aclose()


def create_proxy_router(
    store: TraceStore,
    registry: ProxyRouteRegistry,
    *,
    emit_event: EventSink | None = None,
    http_client: httpx.AsyncClient | None = None,
    default_run_id_getter: RunIdGetter | None = None,
) -> APIRouter:
    router = APIRouter()
    runtime = _ProxyRuntime(store, registry, emit_event, http_client, default_run_id_getter)

    async def _endpoint(request: Request, route_id: str, rest: str = "") -> Response:
        return await _forward_request(request, route_id, rest, runtime)

    router.add_api_route("/proxy/{route_id}", _endpoint, methods=_PROXY_METHODS)
    router.add_api_route("/proxy/{route_id}/{rest:path}", _endpoint, methods=_PROXY_METHODS)
    return router
