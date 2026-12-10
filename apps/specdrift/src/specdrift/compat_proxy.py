"""Lightweight local HTTP compatibility shim for OpenMinion 0.1.25 OpenAI-compatible gateways.

OpenMinion 0.1.25's non-streaming OpenAI adapter (providers/openai/adapter.py) omits
`"stream": false` from /v1/chat/completions payloads. Gateways that default to SSE when
`stream` is omitted return `text/event-stream`, causing OpenMinion to raise
`ProviderError: openai response was not valid JSON`.

This optional context manager binds 127.0.0.1:0, injects `"stream": false` only when
the client omitted `"stream"`, and forwards all requests verbatim to the upstream gateway.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterator


@contextmanager
def non_stream_compat_proxy(upstream_base_url: str) -> Iterator[str]:
    upstream = upstream_base_url.rstrip("/")

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b""
            ct = self.headers.get("Content-Type", "application/json")
            if "json" in ct.lower() and raw:
                try:
                    obj = json.loads(raw.decode("utf-8"))
                    if isinstance(obj, dict) and "stream" not in obj:
                        obj["stream"] = False
                        raw = json.dumps(obj).encode("utf-8")
                except json.JSONDecodeError:
                    pass
            target = f"{upstream}{self.path}"
            headers = {"Content-Type": ct}
            auth = self.headers.get("Authorization")
            if auth:
                headers["Authorization"] = auth
            req = urllib.request.Request(target, data=raw, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    body = resp.read()
                    self.send_response(resp.status)
                    self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
            except urllib.error.HTTPError as err:
                body = err.read() if err.fp else b""
                try:
                    self.send_response(err.code)
                    self.send_header("Content-Type", err.headers.get("Content-Type", "application/json") if err.headers else "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
