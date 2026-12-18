"""Andal gateway: an OpenAI-compatible reliability proxy for open models.

OpenMinion (or any OpenAI-compatible client) points at this gateway. The
gateway forwards to Cortensor Portal / OpenRouter / any upstream, then:

* retries transient upstream failures (429, 5xx, timeouts, empty bodies),
* escalates ``max_tokens`` when an answer comes back empty and truncated,
* repairs tool calls and JSON content (see ``repairs.py``),
* writes one JSONL ledger line per request so every claim is measurable.

A model alias prefixed with ``raw/`` gets the same forwarding and logging but
no retries, escalation or repairs. That is the baseline the bench compares
against, so both arms share identical transport and accounting.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

from . import repairs as R

MAX_TOKENS_ESCALATED = "max_tokens_escalated"
TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524}
# Upstreams that validate tool calls server-side (Groq behind OpenRouter, for
# example) reject a sampled call with HTTP 400. Resampling usually succeeds.
TOOL_VALIDATION_MARKERS = ("tool call validation failed", "tool_use_failed",
                           "failed to call a function", "failed_generation")


def retry_reason(status: int, body: dict | None, text: str) -> str:
    """Why a failed upstream call is worth retrying, or "" if it is not."""
    if status == 599:
        return "network"
    if "model_tool_contract_violation" in text:  # Cortensor Portal validates tool args, then 502s
        return "upstream_tool_contract"
    if status in TRANSIENT_STATUS:
        return f"http_{status}"
    if status == 400 and any(m in text.lower() for m in TOOL_VALIDATION_MARKERS):
        return "upstream_tool_validation_400"
    if status == 200 and not (isinstance(body, dict) and body.get("choices")):
        return "malformed_200"
    return ""

DEFAULT_CONFIG: dict[str, Any] = {
    "listen": "127.0.0.1:8787",
    "gateway_key": "",  # set (or ANDAL_GATEWAY_KEY) to require "Authorization: Bearer <key>"
    "ledger": "runs/ledger.jsonl",
    "trace_dir": "",  # set (or ANDAL_TRACE_DIR) to keep full request/response bodies
    "timeout_seconds": 300,  # Portal cold starts measured at ~160 s
    "max_retries": 2,
    "max_tokens_floor": 0,
    "max_tokens_ceiling": 8192,
    "upstreams": {
        "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY"},
        "hf": {"base_url": "https://router.huggingface.co/v1", "api_key_env": "HF_TOKEN",
               "api_key_file": "~/.cache/huggingface/token"},  # written by `hf auth login`
        "portal": {"base_url": "https://api.cortensor.app/v1", "api_key_env": "CORTENSOR_API_KEY"},
        # control arm: a frontier model on the same tasks (not a Cortensor model)
        "claude": {"kind": "anthropic", "base_url": "", "api_key_env": "ANTHROPIC_API_KEY"},
    },
    # Aliases named after the Cortensor Portal models; the default route uses the
    # same open-weight models on OpenRouter so the bench runs without a Portal key.
    "models": {
        "gpt-oss-20b": {"upstream": "openrouter", "model": "openai/gpt-oss-20b"},
        "gpt-oss-120b": {"upstream": "openrouter", "model": "openai/gpt-oss-120b"},
        "gemma4": {"upstream": "openrouter", "model": "google/gemma-4-26b-a4b-it"},
        "qwen3.5-9b": {"upstream": "openrouter", "model": "qwen/qwen3.5-9b"},
        # same models on Hugging Face Inference Providers, pinned to one serving stack
        "hf/gpt-oss-20b": {"upstream": "hf", "model": "openai/gpt-oss-20b:deepinfra"},
        "hf/gpt-oss-120b": {"upstream": "hf", "model": "openai/gpt-oss-120b:deepinfra"},
        "hf/gemma4": {"upstream": "hf", "model": "google/gemma-4-26B-A4B-it:deepinfra"},
        "hf/qwen3.5-9b": {"upstream": "hf", "model": "Qwen/Qwen3.5-9B:deepinfra"},
        "portal/oss-20b": {"upstream": "portal", "model": "oss-20b"},
        "portal/gemma4": {"upstream": "portal", "model": "gemma4"},
        "portal/qwen": {"upstream": "portal", "model": "qwen"},
        "claude-haiku": {"upstream": "claude", "model": "claude-haiku-5-5"},
    },
}


def load_config(path: str | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path and Path(path).exists():
        # utf-8-sig: tolerate a BOM written by Windows PowerShell 5 (OpenMinion #1055)
        user = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(value)
            else:
                cfg[key] = value
    cfg["gateway_key"] = os.environ.get("ANDAL_GATEWAY_KEY", cfg.get("gateway_key", ""))
    return cfg


@dataclass
class Route:
    alias: str
    raw: bool
    base_url: str
    api_key: str
    model: str
    kind: str = "openai"  # openai-compatible HTTP, or "anthropic" (Messages API via the SDK)


@dataclass
class Outcome:
    status: int
    body: dict | None
    text: str
    attempts: int = 0
    repairs: list[str] = field(default_factory=list)
    would_repair: list[str] = field(default_factory=list)
    error: str = ""


class Gateway:
    def __init__(self, config: dict, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.client = httpx.Client(timeout=config["timeout_seconds"], transport=transport)
        self._lock = threading.Lock()
        ledger = Path(config["ledger"])
        ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path = ledger

    # ---- routing -------------------------------------------------------
    def resolve(self, alias: str) -> Route:
        raw = alias.startswith("raw/")
        name = alias[4:] if raw else alias
        spec = self.config["models"].get(name)
        if spec is None:  # unknown alias: pass the model id straight to the first upstream
            spec = {"upstream": next(iter(self.config["upstreams"])), "model": name}
        up = self.config["upstreams"][spec["upstream"]]
        key = os.environ.get(up.get("api_key_env", ""), up.get("api_key", ""))
        if not key and up.get("api_key_file"):
            f = Path(up["api_key_file"]).expanduser()
            key = f.read_text(encoding="utf-8").strip() if f.exists() else ""
        return Route(alias, raw, up["base_url"].rstrip("/"), key, spec["model"], up.get("kind", "openai"))

    # ---- upstream ------------------------------------------------------
    def _post(self, route: Route, payload: dict) -> tuple[int, dict | None, str]:
        if route.kind == "anthropic":
            from . import claude
            return claude.post(payload, route.model, route.alias, route.api_key, self.config["timeout_seconds"])
        headers = {"Content-Type": "application/json"}
        if route.api_key:
            headers["Authorization"] = f"Bearer {route.api_key}"
        try:
            r = self.client.post(f"{route.base_url}/chat/completions", json=payload, headers=headers)
        except httpx.HTTPError as exc:
            return 599, None, f"{type(exc).__name__}: {exc}"
        try:
            body = r.json()
        except ValueError:
            body = None
        return r.status_code, body, r.text

    def complete(self, request: dict) -> tuple[Outcome, Route]:
        """Forward one request; on the andal arm, repair and retry until usable.

        Each attempt is: call upstream -> classify failure -> repair content ->
        check the result is usable for the agent runtime. Retries are bounded by
        ``max_retries`` and every reason is recorded. Retrying a completion has
        no side effects (tools run in the agent, not here), so it is always safe.
        """
        route = self.resolve(str(request.get("model", "")))
        payload = {k: v for k, v in request.items() if k not in ("stream", "stream_options")}
        payload["model"] = route.model
        cfg = self.config
        out = Outcome(status=0, body=None, text="")
        if not route.raw and cfg["max_tokens_floor"] and payload.get("max_tokens"):
            payload["max_tokens"] = max(payload["max_tokens"], cfg["max_tokens_floor"])
        retries_left = 0 if route.raw else cfg["max_retries"]

        while True:
            out.attempts += 1
            status, body, text = self._post(route, payload)
            out.status, out.body, out.text = status, body, text
            if not (status == 200 and isinstance(body, dict) and body.get("choices")):
                reason = retry_reason(status, body, text)
                if route.raw:
                    if reason:
                        out.would_repair.append(f"retry:{reason}")
                elif reason and retries_left > 0:
                    retries_left -= 1
                    out.repairs.append(f"retry:{reason}")
                    if reason in ("upstream_tool_contract", "upstream_tool_validation_400"):
                        emulated = R.emulate_forced_tool(payload)
                        if emulated is not None:
                            payload = emulated
                            out.repairs.append(R.FORCED_EMULATED)
                    time.sleep(min(8.0, 1.0 * out.attempts))
                    continue
                out.error = text[:500]
                return out, route

            if R.is_empty_truncation(body):
                current = int(payload.get("max_tokens") or 1024)
                if route.raw:
                    out.would_repair.append(MAX_TOKENS_ESCALATED)
                elif current < cfg["max_tokens_ceiling"] and retries_left > 0:
                    retries_left -= 1
                    payload["max_tokens"] = min(cfg["max_tokens_ceiling"], current * 2)
                    out.repairs.append(MAX_TOKENS_ESCALATED)
                    continue

            fixed, applied = R.repair_response(request, body)
            ok, why = R.is_usable(request, fixed)
            if route.raw:
                out.would_repair += applied
                if not ok:
                    out.would_repair.append(f"retry:{why}")
                return out, route
            out.body = fixed
            out.repairs += applied
            if not ok and retries_left > 0:
                retries_left -= 1
                out.repairs.append(f"retry:{why}")
                continue
            return out, route

    # ---- ledger --------------------------------------------------------
    def record(self, request: dict, out: Outcome, route: Route, started: float) -> None:
        body = out.body or {}
        choice = ((body.get("choices") or [{}])[0]) or {}
        msg = choice.get("message") or {}
        usage = body.get("usage") or {}
        line = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "t": round(time.time(), 3),
            "id": uuid.uuid4().hex[:12],
            "alias": route.alias,
            "arm": "raw" if route.raw else "andal",
            "upstream_model": route.model,
            "upstream": route.base_url,
            "status": out.status,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "attempts": out.attempts,
            "repairs": out.repairs,
            "would_repair": out.would_repair,
            "finish_reason": choice.get("finish_reason"),
            "tools_offered": len(request.get("tools") or []),
            "tool_calls": [c.get("function", {}).get("name") for c in msg.get("tool_calls") or []],
            "content_chars": len(msg.get("content") or ""),
            "empty": R.is_empty(body) if body else True,
            "json_requested": R.wants_json(request),
            "max_tokens": request.get("max_tokens"),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "error": out.error,
        }
        with self._lock, self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
        trace_dir = os.environ.get("ANDAL_TRACE_DIR") or self.config.get("trace_dir")
        if trace_dir:
            Path(trace_dir).mkdir(parents=True, exist_ok=True)
            trace = {"ledger": line, "request": request, "response": out.body, "raw_text": out.text[:4000]}
            (Path(trace_dir) / f"{line['id']}.json").write_text(json.dumps(trace, indent=1), encoding="utf-8")


def sse_chunks(body: dict) -> list[bytes]:
    """Re-emit a complete response as an OpenAI streaming sequence."""
    choice = ((body.get("choices") or [{}])[0]) or {}
    msg = choice.get("message") or {}
    base = {"id": body.get("id", f"chatcmpl-{uuid.uuid4().hex}"), "object": "chat.completion.chunk",
            "created": body.get("created", int(time.time())), "model": body.get("model", "")}

    def chunk(delta: dict, finish: str | None = None) -> bytes:
        data = dict(base, choices=[{"index": 0, "delta": delta, "finish_reason": finish}])
        return f"data: {json.dumps(data)}\n\n".encode()

    out = [chunk({"role": "assistant", "content": msg.get("content") or ""})]
    for i, call in enumerate(msg.get("tool_calls") or []):
        out.append(chunk({"tool_calls": [dict(call, index=i)]}))
    out.append(chunk({}, choice.get("finish_reason") or "stop"))
    if body.get("usage"):
        out.append(f"data: {json.dumps(dict(base, choices=[], usage=body['usage']))}\n\n".encode())
    out.append(b"data: [DONE]\n\n")
    return out


def make_handler(gw: Gateway):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet; the ledger is the log
            pass

        def _send(self, status: int, payload: bytes, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path.rstrip("/").endswith("/models"):
                names = list(gw.config["models"]) + [f"raw/{m}" for m in gw.config["models"]]
                data = {"object": "list", "data": [{"id": n, "object": "model"} for n in names]}
                return self._send(200, json.dumps(data).encode())
            if self.path.rstrip("/") in ("", "/health"):
                return self._send(200, b'{"ok":true}')
            self._send(404, b'{"error":"not found"}')

        def _refuse(self) -> bool:
            """Block browser-driven requests (CSRF, DNS rebinding) to this credentialed proxy."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in ("127.0.0.1", "localhost", "::1") and not gw.config.get("gateway_key"):
                self._send(403, b'{"error":"non-loopback Host; set gateway_key to serve remotely"}')
                return True
            if self.headers.get("Origin"):  # browsers send Origin; agent HTTP clients do not
                self._send(403, b'{"error":"browser-origin requests are not accepted"}')
                return True
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self._send(415, b'{"error":"Content-Type must be application/json"}')
                return True
            key = gw.config.get("gateway_key")
            if key and self.headers.get("Authorization") != f"Bearer {key}":
                self._send(401, b'{"error":"bad gateway key"}')
                return True
            return False

        def do_POST(self):
            if not self.path.rstrip("/").endswith("/chat/completions"):
                return self._send(404, b'{"error":"only /v1/chat/completions is proxied"}')
            if self._refuse():
                return None
            started = time.monotonic()
            try:
                request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except ValueError:
                return self._send(400, b'{"error":"invalid JSON"}')
            out, route = gw.complete(request)
            gw.record(request, out, route, started)
            if out.body is None or out.status != 200:
                return self._send(out.status if out.status != 599 else 502,
                                  out.text.encode() or b'{"error":"upstream failed"}')
            if request.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                for part in sse_chunks(out.body):
                    self.wfile.write(part)
                return None
            return self._send(200, json.dumps(out.body).encode())

    return Handler


def serve(config: dict) -> ThreadingHTTPServer:
    host, port = config["listen"].rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost", "::1") and not config.get("gateway_key"):
        raise SystemExit("refusing to listen on a non-loopback address without gateway_key / ANDAL_GATEWAY_KEY")
    gw = Gateway(config)
    server = ThreadingHTTPServer((host, int(port)), make_handler(gw))
    server.gateway = gw  # type: ignore[attr-defined]
    return server
