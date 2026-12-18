"""Local OpenAI-compatible proxy that records what the runtime actually sent.

Why a proxy: the SDK's skill selection and capsule assembly happen inside the
runtime, and the runtime does not expose "which skill text reached the model"
as an API. Pointing the provider ``base_url`` at ``127.0.0.1`` gives the app a
ground truth it can check itself: the request body is scanned for the runbook
markers, and the reply is either served by the deterministic fixture (offline)
or streamed through to the real provider.

The proxy also redacts the ``Authorization`` header before writing a record, so
a captured trace can be attached to a bug report without leaking a key.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from typing import Any, Callable

from . import fixture

_MARKER_RE = re.compile(r"<!--\s*marker:([A-Za-z0-9\-]+)([SE])\s*-->")

Responder = Callable[[dict[str, Any]], str]


@dataclass
class CaptureRecord:
    index: int
    path: str
    at: str
    body: dict[str, Any]
    markers: list[str] = field(default_factory=list)
    mode: str = "fixture"
    status: int = 200
    reply_excerpt: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "path": self.path,
            "at": self.at,
            "mode": self.mode,
            "status": self.status,
            "markers": list(self.markers),
            "reply_excerpt": self.reply_excerpt,
            "body": self.body,
        }


def markers_in(payload: Any) -> list[str]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    found: list[str] = []
    for match in _MARKER_RE.finditer(text):
        token = f"{match.group(1)}{match.group(2)}"
        if token not in found:
            found.append(token)
    return found


class CaptureStore:
    """In-process record of every proxied call."""

    def __init__(self) -> None:
        self.records: list[CaptureRecord] = []
        self._lock = threading.Lock()

    def add(self, record: CaptureRecord) -> None:
        with self._lock:
            self.records.append(record)

    def reset(self) -> None:
        with self._lock:
            self.records.clear()

    @property
    def calls(self) -> int:
        return len(self.records)

    def markers(self) -> list[str]:
        found: list[str] = []
        for record in self.records:
            for marker in record.markers:
                if marker not in found:
                    found.append(marker)
        return found

    def dump(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            for record in self.records:
                handle.write(json.dumps(record.to_json(), ensure_ascii=False) + "\n")


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, {"error": {"message": "invalid JSON body"}})
            return

        store: CaptureStore = self.server.store  # type: ignore[attr-defined]
        mode: str = self.server.mode  # type: ignore[attr-defined]
        responder: Responder = self.server.responder  # type: ignore[attr-defined]

        status = 200
        if mode == "passthrough" and self.server.upstream:  # type: ignore[attr-defined]
            try:
                status, payload = _passthrough(
                    self.server.upstream,  # type: ignore[attr-defined]
                    self.path,
                    body,
                    dict(self.headers),
                )
                content = payload["choices"][0]["message"].get("content") or ""
            except Exception as exc:  # noqa: BLE001 - surfaced to the caller as 502
                status = 502
                content = ""
                payload = {"error": {"message": f"upstream failed: {exc}"}}
        else:
            content = responder(body)
            payload = _completion(body, content)

        record = CaptureRecord(
            index=store.calls,
            path=self.path,
            at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            body=body,
            markers=markers_in(body),
            mode=mode,
            status=status,
            reply_excerpt=str(content)[:400],
        )
        store.add(record)
        self._send(status, payload)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path.rstrip("/").endswith("/models"):
            self._send(200, {"object": "list", "data": [{"id": "fixture", "object": "model"}]})
            return
        self._send(404, {"error": {"message": "not found"}})

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args: Any) -> None:  # silence stderr noise
        return


def _completion(request_body: dict[str, Any], content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fixture",
        "object": "chat.completion",
        "created": 0,
        "model": request_body.get("model") or "fixture",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _upstream_url(upstream: str, path: str) -> str:
    """Join the client path onto the provider base URL without doubling the API root.

    The client always speaks ``/v1/chat/completions`` (that is what the app's
    ``base_url`` produces). Providers differ in where their OpenAI-compatible root
    lives: ``https://api.openai.com/v1``, ``https://api.groq.com/openai/v1`` and
    Gemini's ``https://generativelanguage.googleapis.com/v1beta/openai`` all already
    carry a path, so the client's leading ``/v1`` is dropped for them and kept for a
    bare host.
    """

    base = upstream.rstrip("/")
    tail = path
    host_and_path = base.split("://", 1)[-1]
    if tail.startswith("/v1/") and "/" in host_and_path:
        tail = tail[len("/v1") :]
    return base + tail


def _passthrough(
    upstream: str,
    path: str,
    body: dict[str, Any],
    headers: dict[str, str],
) -> tuple[int, dict[str, Any]]:
    import httpx

    url = _upstream_url(upstream, path)
    forward = {
        key: value
        for key, value in headers.items()
        if key.lower() in {"authorization", "content-type"}
    }
    response = httpx.post(url, json=body, headers=forward, timeout=180.0)
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {
            "error": {"message": f"upstream returned non-JSON ({response.status_code}): {response.text[:200]}"}
        }


class CaptureProxy:
    """Context manager that serves the fixture (or passes through) on localhost."""

    def __init__(
        self,
        *,
        mode: str = "fixture",
        upstream: str | None = None,
        responder: Responder | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self.mode = mode
        self.upstream = upstream
        self.responder = responder or fixture.respond
        self.host = host
        self.port = port
        self.store = CaptureStore()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self._port}/v1"

    @property
    def _port(self) -> int:
        if self._server is not None:
            return int(self._server.server_address[1])
        return self.port

    def __enter__(self) -> "CaptureProxy":
        server = ThreadingHTTPServer((self.host, self.port), _Handler)
        server.daemon_threads = True
        server.store = self.store  # type: ignore[attr-defined]
        server.mode = self.mode  # type: ignore[attr-defined]
        server.responder = self.responder  # type: ignore[attr-defined]
        server.upstream = self.upstream  # type: ignore[attr-defined]
        self._server = server
        thread = threading.Thread(target=server.serve_forever, daemon=True, name="capture-proxy")
        thread.start()
        self._thread = thread
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
