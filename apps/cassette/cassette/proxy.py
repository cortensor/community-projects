"""Two tiny HTTP servers that sit between an OpenMinion agent and its model.

record  — forwards every /api/chat call to the real model and appends it to a cassette
replay  — answers /api/chat from the cassette, with no model and no network

Both speak the Ollama chat protocol (and the OpenAI-compatible one), so they work with
any provider OpenMinion already supports.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .store import Cassette, is_chat_path, request_key, strip_volatile

DEFAULT_UPSTREAM = "http://127.0.0.1:11434"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "cassette/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep demo output clean
        pass

    # -- plumbing ---------------------------------------------------------
    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _send(self, status: int, raw: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        self.server.handle_get(self)  # type: ignore[attr-defined]

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        self.server.handle_post(self)  # type: ignore[attr-defined]


class _Proxy(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, cassette: Cassette, *, upstream: str, mode: str, strict: bool) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.cassette = cassette
        self.upstream = upstream.rstrip("/")
        self.mode = mode
        self.strict = strict
        self.chat_calls = 0
        self.misses: list[dict[str, Any]] = []
        self._thread: threading.Thread | None = None
        self.timeline: list[dict[str, Any]] = []
        self.cursor = 0

    # -- lifecycle --------------------------------------------------------
    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "_Proxy":
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()

    # -- request handling -------------------------------------------------
    def handle_get(self, handler: _Handler) -> None:
        path = handler.path.split("?")[0]
        if path == "/api/version":
            body = json.dumps({"version": "cassette-replay" if self.mode == "replay" else "cassette"}).encode()
            handler._send(200, body)
            return
        if path == "/api/tags" and self.mode == "replay":
            models = sorted({(e.request or {}).get("model", "") for e in self.cassette.entries} - {""})
            body = json.dumps({"models": [{"name": m, "model": m} for m in models]}).encode()
            handler._send(200, body)
            return
        handler._send(200, json.dumps({"status": "ok"}).encode())

    def handle_post(self, handler: _Handler) -> None:
        path = handler.path.split("?")[0]
        raw = handler._read_body()
        if not is_chat_path(path):
            handler._send(200, json.dumps({"status": "ok"}).encode())
            return
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            handler._send(400, json.dumps({"error": "invalid json"}).encode())
            return

        self.chat_calls += 1
        self.timeline.append({"path": path, "start": time.time(), "event": "start"})
        if self.mode == "record":
            self._record(handler, path, body)
        else:
            self._replay(handler, path, body)

    def _record(self, handler: _Handler, path: str, body: dict[str, Any]) -> None:
        payload = dict(body)
        payload["stream"] = False  # keep one response per request in the cassette
        request = urllib.request.Request(
            f"{self.upstream}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as resp:
                status = resp.status
                raw = resp.read()
        except Exception as exc:  # upstream down: surface it instead of hiding it
            handler._send(502, json.dumps({"error": f"upstream failed: {exc}"}).encode())
            return
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            parsed = None
        self.timeline.append({"path": path, "end": time.time(), "event": "end"})
        self.cassette.add(
            path=path,
            request=strip_volatile(payload),
            response=parsed,
            status=status,
            raw=raw.decode("utf-8", errors="replace"),
        )
        handler._send(status, raw)

    def _replay(self, handler: _Handler, path: str, body: dict[str, Any]) -> None:
        """Serve the recording in order; flag when a request no longer matches it."""
        entries = self.cassette.entries
        if self.cursor >= len(entries):
            self._miss(handler, body, "the run asked for more model calls than were recorded")
            return
        entry = entries[self.cursor]
        self.cursor += 1
        drift = entry.key != request_key(path, body)
        if drift:
            _closest, detail = self.cassette.closest(path, body)
            self.misses.append({"kind": "drift", "call": self.cursor, "detail": detail})
            try:
                (self.cassette.path.parent / f"drift_{self.cursor}.json").write_text(
                    json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:
                pass
            print(f"  ~ drift at request {self.cursor}: {detail.splitlines()[0]}", flush=True)
            if self.strict:
                self._miss(handler, body, f"prompt drift at request {self.cursor}: {detail.splitlines()[0]}")
                return
        handler._send(entry.status or 200, entry.raw.encode("utf-8"))

    def _miss(self, handler: _Handler, body: dict[str, Any], detail: str) -> None:
        self.misses.append({"kind": "miss", "call": self.cursor, "detail": detail})
        try:
            dump = self.cassette.path.parent / f"miss_{self.chat_calls}.json"
            dump.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        error = {
            "error": "cassette_miss",
            "message": "no recorded model response left for this request",
            "detail": detail,
            "chat_call": self.chat_calls,
        }
        handler._send(409, json.dumps(error, ensure_ascii=False).encode())


def start_record(cassette: Cassette, *, upstream: str = DEFAULT_UPSTREAM) -> _Proxy:
    return _Proxy(cassette, upstream=upstream, mode="record", strict=True).start()


def start_replay(cassette: Cassette, *, strict: bool = True) -> _Proxy:
    return _Proxy(cassette, upstream=DEFAULT_UPSTREAM, mode="replay", strict=strict).start()


def write_agent_config(path: Path, *, base_url: str, model: str) -> Path:
    """A minimal OpenMinion config pointing at the proxy, derived from the local one."""
    config = {
        "agents": {
            "openminion": {
                "name": "openminion",
                "default_channel": "console",
                "provider": "ollama",
                "model": model,
                "role": "",
                "system_prompt": "",
                "thinking": "",
            }
        },
        "providers": {
            "ollama": {
                "base_url": base_url,
                "model": model,
                "tool_call_strategy": "fallback",
                "timeout_seconds": 120,
                "api_key": "",
                "api_key_env": "OLLAMA_API_KEY",
            }
        },
        "storage": {"backend": "sqlite"},
        "action_policy": {
            "mode": "auto",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path
