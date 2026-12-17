"""Offline tests for redaction, SSE parsing, proxy routing and CLI wrap."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from minion_xray import proxy as px
from minion_xray.models import PROVIDER_PRESETS, TraceRunDetail, WSEventType
from minion_xray.proxy.cli_wrap import build_wrap_env, format_wrap_summary, run_wrapped_command
from minion_xray.proxy.routes import _join_upstream_url
from minion_xray.storage.db import TraceStore

_CHAT_OK = b'{"model":"m","choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":5,"completion_tokens":1}}'
_SSE_HEADERS = {"content-type": "text/event-stream"}
_SSE_UP_HEADERS = {"content-type": "text/event-stream", "x-upstream": "yes"}


def _feed_split(acc: px.SSEAccumulator, raw: bytes, step: int = 2) -> None:
    for index in range(0, len(raw), step):
        acc.feed(raw[index : index + step])


def _make_app(store: TraceStore, registry: px.ProxyRouteRegistry, **kwargs: Any) -> FastAPI:
    app = FastAPI()
    app.include_router(px.create_proxy_router(store, registry, **kwargs))
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


def test_redaction_helpers() -> None:
    assert px.mask_secret("") == "" and px.mask_secret("12345678") == "***"
    assert px.mask_secret("sk-1234567890abcdef") == "sk-1...cdef"
    headers = {"Authorization": "Bearer sk-live-secret-123456", "X-API-Key": "sk-ant-1234567890"}
    headers.update({"api-key": "sk-plainkey123456", "COOKIE": "session=abcdef123456"})
    headers.update(
        {"Set-Cookie": "sid=cookie12345678", "Proxy-Authorization": "Bearer proxy-token-123456"}
    )
    headers.update({"X-Auth-Token": "auth_token_123456", "Content-Type": "application/json"})
    out = px.redact_headers(headers)
    assert out["Content-Type"] == "application/json" and set(out) == set(headers)
    assert out["Authorization"] == "Bearer sk-l...3456" and out["X-API-Key"] == "sk-a...7890"
    blob = json.dumps(out)
    for s in (
        "sk-live-secret-123456",
        "sk-ant-1234567890",
        "sk-plainkey123456",
        "session=abcdef123456",
    ):
        assert s not in blob
    assert "sid=cookie12345678" not in blob and "proxy-token-123456" not in blob
    assert "auth_token_123456" not in blob
    text = "a sk-abcdefgh12345678 b sk-ant-zyxwvu9876543210 c Bearer eyJsecret.token-12345 api_key=plainsecret12345"
    red = px.redact_text_secrets(text)
    assert "sk-abcdefgh12345678" not in red and "sk-ant-zyxwvu9876543210" not in red
    assert "eyJsecret.token-12345" not in red and "plainsecret12345" not in red
    assert "sk-a...5678" in red and "Bearer eyJs...2345" in red and "api_key=plai...2345" in red
    payload = {"m": "Bearer tok_1234567890 sk-ant-1234567890", "n": 3, "ok": True}
    payload["xs"] = ["sk-abcdef123456", 4, None]
    clean = px.redact_json_payload(payload)
    dumped = json.dumps(clean)
    assert "tok_1234567890" not in dumped and "sk-ant-1234567890" not in dumped
    assert "sk-abcdef123456" not in dumped and clean["n"] == 3 and clean["ok"] is True
    assert clean["xs"][1:] == [4, None] and clean["m"].startswith("Bearer tok_")


def test_sse_chat_split_ttft_and_estimated() -> None:
    acc = px.SSEAccumulator("openai_chat", time.monotonic() - 0.15)
    raw = (
        'data: {"model":"deepseek-chat","choices":[{"delta":{"content":"你好"}}]}\n\n'
        'data: {"model":"deepseek-chat","choices":[{"delta":{"content":"世界","tool_calls":[{"index":0,"function":{"name":"lookup","arguments":"{"}}]}}]}\n\n'
        'data: {"model":"deepseek-chat","choices":[],"usage":{"prompt_tokens":120,"completion_tokens":30,"prompt_cache_hit_tokens":96}}\n\ndata: [DONE]\n\n'
    ).encode()
    _feed_split(acc, raw)
    parsed = acc.finish()
    assert (parsed.model, parsed.assistant_text, parsed.tool_calls) == (
        "deepseek-chat",
        "你好世界",
        ["lookup"],
    )
    assert (parsed.input_tokens, parsed.output_tokens, parsed.cached_input_tokens) == (120, 30, 96)
    assert (
        parsed.usage_source == "provider" and parsed.ttft_ms is not None and parsed.ttft_ms >= 100
    )
    muted = px.SSEAccumulator("openai_chat", time.monotonic())
    _feed_split(muted, b'data: {"model":"m","choices":[{"delta":{"content":"hi"}}]}\n\n')
    estimated = muted.finish()
    assert (estimated.usage_source, estimated.input_tokens, estimated.output_tokens) == (
        "estimated",
        None,
        None,
    )
    assert estimated.cached_input_tokens == 0 and estimated.assistant_text == "hi"
    details = px.SSEAccumulator("openai_chat", time.monotonic())
    details.feed_json_response(
        b'{"model":"gpt-4o","choices":[{"message":{"content":"ok","tool_calls":[{"function":{"name":"f"}}]}}],"usage":{"prompt_tokens":50,"completion_tokens":5,"prompt_tokens_details":{"cached_tokens":40}}}'
    )
    parsed_json = details.finish()
    assert (
        parsed_json.input_tokens,
        parsed_json.output_tokens,
        parsed_json.cached_input_tokens,
    ) == (50, 5, 40)
    assert parsed_json.usage_source == "provider" and parsed_json.tool_calls == ["f"]


def test_sse_responses_and_anthropic() -> None:
    resp = px.SSEAccumulator("openai_responses", time.monotonic())
    events = (
        'event: response.output_text.delta\ndata: {"type":"response.output_text.delta","delta":"你好"}\n\n'
        'event: response.output_item.added\ndata: {"type":"response.output_item.added","item":{"type":"function_call","id":"fc_1","name":"calculator"}}\n\n'
        'event: response.completed\ndata: {"type":"response.completed","response":{"model":"gpt-5-codex","usage":{"input_tokens":200,"output_tokens":25,"input_tokens_details":{"cached_tokens":150}},"output":[]}}\n\n'
    ).encode()
    _feed_split(resp, events)
    parsed = resp.finish()
    assert (parsed.model, parsed.assistant_text, parsed.tool_calls) == (
        "gpt-5-codex",
        "你好",
        ["calculator"],
    )
    assert (parsed.input_tokens, parsed.output_tokens, parsed.cached_input_tokens) == (200, 25, 150)
    assert parsed.usage_source == "provider" and parsed.ttft_ms is not None
    rj = px.SSEAccumulator("openai_responses", time.monotonic())
    rj.feed_json_response(
        b'{"model":"gpt-5","output":[{"type":"message","content":[{"type":"output_text","text":"done"}]},{"type":"function_call","id":"fc_9","name":"search"}],"usage":{"input_tokens":50,"output_tokens":10,"input_tokens_details":{"cached_tokens":20}}}'
    )
    rp = rj.finish()
    assert (rp.assistant_text, rp.tool_calls) == ("done", ["search"])
    assert (rp.input_tokens, rp.output_tokens, rp.cached_input_tokens) == (50, 10, 20)
    anthropic = px.SSEAccumulator("anthropic_messages", time.monotonic())
    anth = (
        'event: message_start\ndata: {"type":"message_start","message":{"model":"claude-sonnet","usage":{"input_tokens":10,"cache_read_input_tokens":70,"cache_creation_input_tokens":20,"output_tokens":1}}}\n\n'
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"tu_1","name":"bash"}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"中文回答"}}\n\n'
        'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":17}}\n\nevent: message_stop\ndata: {"type":"message_stop"}\n\n'
    ).encode()
    _feed_split(anthropic, anth)
    ap = anthropic.finish()
    assert (ap.model, ap.assistant_text, ap.tool_calls) == ("claude-sonnet", "中文回答", ["bash"])
    assert (ap.input_tokens, ap.output_tokens, ap.cached_input_tokens) == (100, 17, 70)
    assert ap.usage_source == "provider" and ap.ttft_ms is not None
    aj = px.SSEAccumulator("anthropic_messages", time.monotonic())
    aj.feed_json_response(
        b'{"type":"message","model":"claude-sonnet","content":[{"type":"text","text":"hi"},{"type":"tool_use","id":"tu","name":"calc"}],"usage":{"input_tokens":12,"cache_read_input_tokens":3,"output_tokens":4}}'
    )
    ajp = aj.finish()
    assert (ajp.assistant_text, ajp.tool_calls) == ("hi", ["calc"])
    assert (ajp.input_tokens, ajp.output_tokens, ajp.cached_input_tokens) == (15, 4, 3)


async def test_proxy_stream_events_and_redaction(tmp_db_path: Path) -> None:
    store = TraceStore(tmp_db_path)
    store.create_run(title="Stream", run_id="run_stream", source="live")
    registry = px.ProxyRouteRegistry()
    registry.register("deepseek", "https://upstream.local/v1")
    events: list[Any] = []
    captured: dict[str, Any] = {}
    secret = "sk-supersecretkey12345"
    sse = (
        'data: {"model":"deepseek-chat","choices":[{"delta":{"content":"你好"}}]}\n\n'
        'data: {"model":"deepseek-chat","choices":[],"usage":{"prompt_tokens":100,"completion_tokens":20,"prompt_cache_hit_tokens":80}}\n\ndata: [DONE]\n\n'
    ).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, headers=_SSE_UP_HEADERS, content=sse)

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, registry, emit_event=events.append, http_client=upstream)
    payload = {"model": "deepseek-chat", "stream": True}
    payload["stream_options"] = {"include_obfuscated": True}
    payload["messages"] = [{"role": "user", "content": f"我的 key 是 {secret}"}]
    async with upstream, _client(app) as client:
        url = "/proxy/deepseek/run_stream/v1/chat/completions?trace=1"
        resp = await client.post(url, json=payload, headers={"Authorization": f"Bearer {secret}"})
    assert resp.status_code == 200 and resp.text == sse.decode()
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "connection" not in resp.headers and resp.headers["x-upstream"] == "yes"
    assert captured["url"] == "https://upstream.local/v1/chat/completions?trace=1"
    assert captured["headers"]["authorization"] == f"Bearer {secret}"
    assert captured["headers"]["accept-encoding"] == "identity"
    assert captured["body"]["stream_options"] == {"include_obfuscated": True, "include_usage": True}
    assert events[0].type == WSEventType.PROXY_CALL_STARTED and len(events) == 3
    assert events[1].type == WSEventType.PROXY_CALL_COMPLETED
    assert events[2].type == WSEventType.ANALYZER_FINDINGS_UPDATED
    done = events[1].payload
    assert done["model"] == "deepseek-chat" and done["input_tokens"] == 100
    assert done["output_tokens"] == 20 and done["cached_input_tokens"] == 80
    assert done["cache_hit_ratio"] == 0.8 and isinstance(events[2].payload["findings"], list)
    calls = store.get_calls_for_run("run_stream")
    assert len(calls) == 1 and calls[0].ttft_ms is not None
    raw = store.get_last_call_raw("run_stream")
    assert raw is not None and raw[1] is not None
    assert secret not in json.dumps(raw[1]) and "sk-s...2345" in json.dumps(raw[1])
    with sqlite3.connect(tmp_db_path) as conn:
        rows = conn.execute("SELECT record_json, raw_request_json FROM llm_calls").fetchall()
    assert secret not in repr(rows) and len(rows) == 1
    store.close()


async def test_include_usage_fallback_and_memory(tmp_db_path: Path) -> None:
    store = TraceStore(tmp_db_path)
    registry = px.ProxyRouteRegistry()
    base = "https://fallback.example/v1"
    registry.register("fallback", base)
    seen: list[dict[str, Any]] = []
    sse = b'data: {"model":"m","choices":[{"delta":{"content":"ok"}}],"usage":{"prompt_tokens":10,"completion_tokens":2}}\n\ndata: [DONE]\n\n'

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if "stream_options" in body:
            return httpx.Response(400, json={"error": {"message": "stream_options unsupported"}})
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, registry, http_client=upstream)
    payload = {"model": "m", "stream": True, "stream_options": {"custom": 1}}
    payload["messages"] = [{"role": "user", "content": "hi"}]
    async with upstream, _client(app) as client:
        path = "/proxy/fallback/run_fallback/v1/chat/completions"
        first = await client.post(path, json=payload)
        second = await client.post(path, json=payload)
    assert first.status_code == 200 and "ok" in first.text and second.status_code == 200
    assert len(seen) == 3 and seen[0]["stream_options"] == {"custom": 1, "include_usage": True}
    assert "stream_options" not in seen[1] and "stream_options" not in seen[2]
    assert registry.supports_include_usage(base) is False and store.run_exists("run_fallback")
    assert len(store.get_calls_for_run("run_fallback")) == 2
    store.close()


async def test_paths_registry_protocol_and_empty_upstream_path(tmp_db_path: Path) -> None:
    registry = px.ProxyRouteRegistry.from_presets()
    assert set(registry.list_routes()) == set(PROVIDER_PRESETS)
    assert registry.get_upstream("deepseek") == PROVIDER_PRESETS["deepseek"].upstream_base_url
    assert registry.get_upstream("missing") is None and registry.supports_include_usage(
        "https://x.test/v1"
    )
    registry.mark_include_usage_unsupported("https://x.test/v1/")
    assert registry.supports_include_usage("https://x.test/v1") is False
    assert px.detect_protocol("/v1/chat/completions", None) == "openai_chat"
    assert px.detect_protocol("v1/responses", {}) == "openai_responses"
    assert px.detect_protocol("/v1/messages", {}) == "anthropic_messages"
    assert px.detect_protocol("/v1/models", None) == "unknown"
    assert px.detect_protocol("", {"messages": [], "system": "x"}) == "anthropic_messages"
    assert px.detect_protocol("", {"input": "hi", "model": "m"}) == "openai_responses"
    store = TraceStore(tmp_db_path)
    local = px.ProxyRouteRegistry()
    local.register("demo", "https://u.example/v1/")
    local.register("cort", "https://cort.example/api/v2/completions")
    store.create_run(title="Empty", run_id="run_empty", source="live")
    store.create_run(title="Custom", run_id="custom-run-id", source="live")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, headers={"content-type": "application/json"}, content=_CHAT_OK)

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, local, http_client=upstream, default_run_id_getter=lambda: "run_getter")
    body = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    async with upstream, _client(app) as client:
        hdr = {"X-Minion-Xray-Run-Id": "run_header"}
        r1 = await client.post("/proxy/demo/v1/chat/completions", json=body, headers=hdr)
        r2 = await client.post("/proxy/demo/chat/completions", json=body)
        r3 = await client.post("/proxy/cort/run_empty?abc=1", json=body)
        r4 = await client.post("/proxy/demo/custom-run-id/v1/chat/completions", json=body)
        r404 = await client.post("/proxy/missing/v1/chat/completions", json=body)
    assert [r.status_code for r in (r1, r2, r3, r4)] == [
        200,
        200,
        200,
        200,
    ] and r404.status_code == 404
    assert seen[0] == "https://u.example/v1/chat/completions" and seen[1] == seen[0]
    assert seen[2] == "https://cort.example/api/v2/completions?abc=1"
    assert store.run_exists("run_header") and store.run_exists("run_getter")
    for run_id in ("run_header", "run_getter", "run_empty", "custom-run-id"):
        assert len(store.get_calls_for_run(run_id)) == 1
    store.close()


def test_join_upstream_url_avoids_duplicate_paths() -> None:
    base = "https://example.com/v1/chat/completions"
    assert _join_upstream_url(base, "chat/completions", "") == base
    assert _join_upstream_url(base, "v1/chat/completions", "") == base
    assert _join_upstream_url(base, "/chat/completions", "trace=1") == f"{base}?trace=1"
    assert (
        _join_upstream_url("https://example.com/v1", "v1/chat/completions", "")
        == "https://example.com/v1/chat/completions"
    )
    assert (
        _join_upstream_url("https://example.com/v1", "chat/completions", "")
        == "https://example.com/v1/chat/completions"
    )


async def test_opencode_session_header_injection(tmp_db_path: Path) -> None:
    store = TraceStore(tmp_db_path)
    registry = px.ProxyRouteRegistry()
    registry.register("opencode_go", "https://opencode.ai/inference/go/openai/v1")
    registry.register("custom", "https://opencode.ai/zen/go/v1")
    registry.register("custom_sub", "https://api.opencode.ai/v1")
    registry.register("other", "https://api.example.com/v1")
    captured: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(dict(request.headers))
        return httpx.Response(200, json=json.loads(_CHAT_OK))

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, registry, http_client=upstream)
    body = {"model": "deepseek-v4.1-flash", "messages": [{"role": "user", "content": "hi"}]}
    async with upstream, _client(app) as client:
        r1 = await client.post("/proxy/opencode_go/run_go/v1/chat/completions", json=body)
        r2 = await client.post("/proxy/custom/run_custom/v1/chat/completions", json=body)
        r3 = await client.post(
            "/proxy/custom/run_custom/v1/chat/completions",
            json=body,
            headers={"X-OpenCode-Session": "ses_caller_choice"},
        )
        r4 = await client.post("/proxy/custom_sub/run_sub/v1/chat/completions", json=body)
        r5 = await client.post("/proxy/opencode_go/models", json=body)
        r6 = await client.post("/proxy/other/run_other/v1/chat/completions", json=body)
    assert [r.status_code for r in (r1, r2, r3, r4, r5, r6)] == [200] * 6
    assert captured[0]["x-opencode-session"] == "ses_run_go"
    assert captured[1]["x-opencode-session"] == "ses_run_custom"
    assert captured[2]["x-opencode-session"] == "ses_caller_choice"
    assert captured[3]["x-opencode-session"] == "ses_run_sub"
    assert captured[4]["x-opencode-session"].startswith("ses_run_")
    assert "x-opencode-session" not in captured[5]
    store.close()


async def test_consecutive_calls_cache_bust_and_finding(tmp_db_path: Path) -> None:
    store = TraceStore(tmp_db_path)
    store.create_run(title="Cache", run_id="run_cache", source="live")
    registry = px.ProxyRouteRegistry()
    registry.register("oai", "http://cache.local/v1")
    events: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        cached = 800 if "alpha" in body["messages"][0]["content"] else 0
        payload = {"model": "gpt-4o", "choices": [{"message": {"content": "ok"}}]}
        payload["usage"] = {"prompt_tokens": 1000, "completion_tokens": 10}
        payload["usage"]["prompt_tokens_details"] = {"cached_tokens": cached}
        return httpx.Response(200, json=payload)

    def chat_body(system: str) -> dict[str, Any]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": "hi"}]
        return {"model": "gpt-4o", "messages": messages}

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, registry, emit_event=events.append, http_client=upstream)
    async with upstream, _client(app) as client:
        url = "/proxy/oai/run_cache/v1/chat/completions"
        r1 = await client.post(url, json=chat_body("alpha policy stable prefix"))
        r2 = await client.post(url, json=chat_body("beta policy changed prefix"))
    assert r1.status_code == 200 and r2.status_code == 200
    calls = store.get_calls_for_run("run_cache")
    assert [c.call_index for c in calls] == [1, 2]
    assert calls[0].cache_hit_ratio == 0.8 and calls[0].cache_diff is None
    assert calls[1].cache_hit_ratio == 0.0 and calls[1].cache_diff is not None
    assert calls[1].cache_diff.divergence_section == "system"
    detail = store.get_run_detail("run_cache")
    assert detail is not None and "CACHE_BUST" in {f.code for f in detail.findings}
    assert detail.finding_count == len(detail.findings) and detail.call_count == 2
    updated = [e for e in events if e.type == WSEventType.ANALYZER_FINDINGS_UPDATED]
    assert updated and any(item["code"] == "CACHE_BUST" for item in updated[-1].payload["findings"])
    store.close()


async def test_streaming_forwards_first_chunk_before_upstream_finishes(tmp_db_path: Path) -> None:
    store = TraceStore(tmp_db_path)
    store.create_run(title="Gate", run_id="run_gate", source="live")
    registry = px.ProxyRouteRegistry()
    registry.register("gate", "http://gate.local/v1")
    release = asyncio.Event()

    class GatedStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> Any:
            yield b'data: {"model":"gate-model","choices":[{"delta":{"content":"first"}}]}\n\n'
            await release.wait()
            yield b'data: {"model":"gate-model","choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\ndata: [DONE]\n\n'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=_SSE_HEADERS, stream=GatedStream())

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = _make_app(store, registry, http_client=upstream)
    body = b'{"model":"gate-model","stream":true,"messages":[{"role":"user","content":"hi"}]}'
    path = "/proxy/gate/run_gate/v1/chat/completions"
    scope: dict[str, Any] = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1"}
    scope.update(method="POST", scheme="http", path=path, raw_path=path.encode())
    scope.update(query_string=b"", root_path="", headers=[(b"content-type", b"application/json")])
    chunks: list[bytes] = []
    first_chunk = asyncio.Event()
    pending = [body]

    async def receive() -> dict[str, Any]:
        if pending:
            return {"type": "http.request", "body": pending.pop(), "more_body": False}
        await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            assert message["status"] == 200
        elif message["type"] == "http.response.body" and message.get("body"):
            chunks.append(message["body"])
            first_chunk.set()

    task = asyncio.create_task(app(scope, receive, send))
    try:
        await asyncio.wait_for(first_chunk.wait(), timeout=1.0)
        assert b"first" in b"".join(chunks) and not task.done()
    finally:
        release.set()
        await task
    assert b"[DONE]" in b"".join(chunks)
    assert store.get_calls_for_run("run_gate")[0].input_tokens == 3
    store.close()


@contextmanager
def _mock_upstream() -> Any:
    payload = b'{"model":"wrap-model","choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":11,"completion_tokens":3}}'

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("content-length", "0")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_wrap_env_summary_and_subprocess(tmp_db_path: Path, capfd: Any) -> None:
    base = {"PATH": "bin", "OPENAI_BASE_URL": "https://old.example"}
    env = build_wrap_env(base, proxy_port=9123, preset="deepseek", run_id="run_abc")
    expected = "http://127.0.0.1:9123/proxy/deepseek/run_abc"
    assert env["OPENAI_BASE_URL"] == env["OPENAI_API_BASE"] == env["ANTHROPIC_BASE_URL"] == expected
    assert env["DEEPSEEK_BASE_URL"] == env["OPENCODE_BASE_URL"] == env["GROQ_BASE_URL"] == expected
    assert "OPENROUTER_BASE_URL" not in env
    assert env["PATH"] == "bin" and base["OPENAI_BASE_URL"] == "https://old.example"
    fields = {"run_id": "run_x", "session_id": "s", "title": "wrap test", "source": "live"}
    fields.update(started_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:00:00Z")
    fields.update(input_tokens=10, output_tokens=5, cached_input_tokens=4, cache_hit_ratio=0.4)
    fields["total_estimated_cost_usd"] = 0.0123
    summary = format_wrap_summary(TraceRunDetail.model_validate(fields))
    assert "wrap test" in summary and "input 10" in summary and "40.0%" in summary
    assert "$0.0123" in summary and "Findings: none" in summary
    with _mock_upstream() as upstream:
        script = (
            "import json, os, urllib.request\n"
            "url = os.environ['OPENAI_BASE_URL'] + '/chat/completions'\n"
            "req = urllib.request.Request(url, data=json.dumps({'model':'wrap-model','messages':[{'role':'user','content':'hi'}]}).encode(), headers={'Content-Type':'application/json','Authorization':'Bearer sk-wrapsecret123456'}, method='POST')\n"
            "with urllib.request.urlopen(req, timeout=5) as resp:\n"
            "    data = json.loads(resp.read())\n"
            "    assert data['usage']['prompt_tokens'] == 11\n"
            "raise SystemExit(7)\n"
        )
        code = run_wrapped_command(
            [sys.executable, "-c", script],
            preset="deepseek",
            upstream_base_url=upstream,
            db_path=tmp_db_path,
            title="wrap-e2e",
        )
    assert code == 7
    captured = capfd.readouterr().out
    assert "wrap-e2e" in captured and "input 11" in captured and "output 3" in captured
    assert "Cache hit rate:" in captured and "Findings" in captured
    store = TraceStore(tmp_db_path)
    try:
        runs = store.list_runs()
        assert len(runs) == 1 and runs[0].title == "wrap-e2e"
        detail = store.get_run_detail(runs[0].run_id)
        assert detail is not None and (
            detail.call_count,
            detail.input_tokens,
            detail.output_tokens,
        ) == (1, 11, 3)
    finally:
        store.close()


def test_doctor_internal_prefix_passthrough_without_polluting_runs(tmp_db_path: Path) -> None:
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(200, content=_CHAT_OK, headers={"content-type": "application/json"})

    async def _run() -> None:
        store = TraceStore(tmp_db_path)
        registry = px.ProxyRouteRegistry()
        registry.register("deepseek", "https://upstream.example/v1")
        upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app = _make_app(store, registry, http_client=upstream)
        try:
            async with _client(app) as client:
                resp = await client.post(
                    "/proxy/deepseek/doctor-demo-bloat-tax/chat/completions",
                    json={
                        "model": "deepseek-chat",
                        "messages": [{"role": "user", "content": "audit"}],
                    },
                )
            assert resp.status_code == 200
            assert seen_paths == ["/v1/chat/completions"]
            assert store.list_runs() == []
        finally:
            await upstream.aclose()
            store.close()

    asyncio.run(_run())
