#!/usr/bin/env python3
"""Schema shim: a loopback proxy between OpenMinion and llama.cpp.

Why this exists (FINDINGS.md F6): OpenMinion 0.1.24 injects a
``task_update`` argument into every tool schema. Its nested
``TaskCondition.key`` carries ``pattern: "^[\\w.-]+$"``. llama.cpp's
JSON-schema-to-GBNF converter cannot translate the ``\\w`` class in that
pattern, so **every** tool-using request fails with
``HTTP 400: Failed to parse grammar``.

The ``pattern`` keyword is a model-facing hint; the runtime validates the
arguments itself. This shim therefore removes ``pattern`` keys from tool
parameter schemas (and structured-output schemas) in transit — nothing
else is modified — and logs every removal. Point the provider's
``base_url`` at the shim (127.0.0.1:8081) instead of llama-server
(127.0.0.1:8080).

Usage: python scripts/schema_shim.py [listen_port] [target_port]
"""

from __future__ import annotations

import http.client
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

LISTEN = int(sys.argv[1]) if len(sys.argv) > 1 else 8081
TARGET = ("127.0.0.1", int(sys.argv[2]) if len(sys.argv) > 2 else 8080)


def strip_patterns(node: object) -> int:
    """Remove every 'pattern' key below node; return how many."""
    removed = 0
    if isinstance(node, dict):
        if "pattern" in node:
            del node["pattern"]
            removed += 1
        for value in node.values():
            removed += strip_patterns(value)
    elif isinstance(node, list):
        for item in node:
            removed += strip_patterns(item)
    return removed


def sanitize(body: bytes) -> tuple[bytes, int]:
    try:
        parsed = json.loads(body)
    except Exception:
        return body, 0
    removed = 0
    for tool in parsed.get("tools") or []:
        fn = tool.get("function") or {}
        if "parameters" in fn:
            removed += strip_patterns(fn["parameters"])
    fmt = parsed.get("response_format") or {}
    if "json_schema" in fmt:
        removed += strip_patterns(fmt["json_schema"])
    if removed:
        return json.dumps(parsed).encode(), removed
    return body, 0


class Handler(BaseHTTPRequestHandler):
    import itertools as _it

    _counter = _it.count(1)

    def log_message(self, *args):  # silence
        pass

    def _forward(self, method: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        removed = 0
        if method == "POST" and body:
            body, removed = sanitize(body)
        conn = http.client.HTTPConnection(*TARGET, timeout=1800)
        headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
        headers["Content-Length"] = str(len(body))
        conn.request(method, self.path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        print(
            f"{method} {self.path} -> {resp.status} "
            f"(patterns stripped: {removed})",
            flush=True,
        )
        if resp.status >= 400:
            import itertools
            import os

            counter = next(Handler._counter)
            dump_dir = os.path.join(os.path.dirname(__file__), "..", "runs")
            path = os.path.join(dump_dir, f"shim-fail-{counter}.json")
            try:
                with open(path, "wb") as fh:
                    fh.write(body + b"\n---RESPONSE---\n" + data)
                print(f"  dumped failing exchange to {path}", flush=True)
            except OSError:
                pass
        self.send_response(resp.status)
        for k, v in resp.getheaders():
            if k.lower() not in ("transfer-encoding", "content-length"):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        conn.close()

    def do_POST(self) -> None:
        self._forward("POST")

    def do_GET(self) -> None:
        self._forward("GET")


if __name__ == "__main__":
    print(f"schema shim on 127.0.0.1:{LISTEN} -> {TARGET[0]}:{TARGET[1]}")
    HTTPServer(("127.0.0.1", LISTEN), Handler).serve_forever()
