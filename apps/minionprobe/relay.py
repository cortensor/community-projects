"""A local relay between OpenMinion and an OpenAI-compatible provider.

Used only by ``minionprobe triage`` in live mode (never by the probes). It
forwards every request unchanged and, in the model's replies, removes the
optional ``task_update`` argument that OpenMinion adds to every tool schema.

Why: some models (Groq ``openai/gpt-oss-120b`` in our runs) fill that optional
field in incompletely, and OpenMinion then ends the whole turn with "Please
restate the current task" (openminion#719, reproduced by probe TOOL-05). When
the field is absent, OpenMinion falls back to the user's message as the
objective, which is the fallback #719 proposes. The relay applies that
fallback on the wire, and counts every removal so the run reports it.

Forced internal steps (``submit_output``) are never modified. Credentials pass
through in the request headers exactly as OpenMinion sends them; the relay
never reads or stores them.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx

FIELD = "task_update"
_HOP_HEADERS = {"host", "content-length", "connection", "accept-encoding", "transfer-encoding"}


def strip_task_update(body: dict[str, Any]) -> int:
    """Remove ``task_update`` from tool-call arguments in a chat completion. Returns the count."""
    removed = 0
    for choice in body.get("choices") or []:
        for call in (choice.get("message") or {}).get("tool_calls") or []:
            fn = call.get("function") or {}
            if fn.get("name") == "submit_output":
                continue
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except (TypeError, ValueError):
                continue
            if isinstance(args, dict) and FIELD in args:
                args.pop(FIELD)
                fn["arguments"] = json.dumps(args)
                removed += 1
    return removed


class TaskUpdateRelay:
    """Threaded relay; use as a context manager. ``upstream`` is the provider base URL."""

    def __init__(self, upstream: str, timeout_s: float = 600.0) -> None:
        self.upstream = upstream.rstrip("/")
        self.timeout_s = timeout_s
        self.removed = 0
        self.requests = 0
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._client = httpx.Client(timeout=timeout_s)

    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __enter__(self) -> "TaskUpdateRelay":
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def _forward(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                data = self.rfile.read(length) if length else None
                headers = {k: v for k, v in self.headers.items() if k.lower() not in _HOP_HEADERS}
                try:
                    resp = relay._client.request(method, relay.upstream + self.path,
                                                 content=data, headers=headers)
                except httpx.HTTPError as exc:
                    self._reply(502, json.dumps({"error": {"message": f"relay: {exc}"}}).encode(),
                                "application/json")
                    return
                payload = resp.content
                if resp.status_code == 200 and "json" in resp.headers.get("content-type", ""):
                    try:
                        body = resp.json()
                        n = strip_task_update(body)
                        if n:
                            with relay._lock:
                                relay.removed += n
                            payload = json.dumps(body).encode()
                    except ValueError:
                        pass
                with relay._lock:
                    relay.requests += 1
                self._reply(resp.status_code, payload, resp.headers.get("content-type", "application/json"))

            def _reply(self, status: int, payload: bytes, ctype: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self) -> None:
                self._forward("POST")

            def do_GET(self) -> None:
                self._forward("GET")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        self._client.close()
