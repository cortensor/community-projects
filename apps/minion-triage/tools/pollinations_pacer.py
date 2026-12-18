#!/usr/bin/env python3
"""Rate-limit pacing proxy for the Pollinations anonymous tier.

Why this exists: the anonymous tier of https://text.pollinations.ai allows
**1 reply every 45 seconds per IP** and answers HTTP 402 when the limit is
hit. A single OpenMinion agent turn issues several provider calls
back-to-back (decide -> tool result -> decide ...), so an unpaced client
fails mid-turn even though every individual call is legitimate.

This tiny stdlib-only proxy sits between OpenMinion and Pollinations:

    OpenMinion --(base_url=http://127.0.0.1:8799/openai)--> pacer --> Pollinations

It serializes upstream requests, enforces a minimum interval between them,
and retries 402/429 responses after the provider's retry delay. It changes
nothing about request or response bodies.

Usage:
    python3 tools/pollinations_pacer.py [--port 8799] [--min-interval 46]

Then point the OpenAI provider config at http://127.0.0.1:<port>/openai
(see agents.paced.json).
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://text.pollinations.ai"

_lock = threading.Lock()
_last_call = 0.0


def _upstream(method: str, path: str, body: bytes | None, headers: dict,
              min_interval: float, max_retries: int) -> tuple[int, bytes, str]:
    global _last_call
    url = UPSTREAM + path
    attempt = 0
    while True:
        with _lock:
            wait = _last_call + min_interval - time.monotonic()
            if wait > 0:
                print(f"[pacer] pacing: sleep {wait:.1f}s", file=sys.stderr, flush=True)
                time.sleep(wait)
            _last_call = time.monotonic()
            req = urllib.request.Request(url, data=body, method=method)
            for key, value in headers.items():
                # accept-encoding is dropped on purpose: urllib does not
                # decompress, and forwarding a gzipped body without its
                # Content-Encoding header corrupts it for the client.
                if key.lower() in ("host", "content-length", "connection", "accept-encoding"):
                    continue
                req.add_header(key, value)
            try:
                with urllib.request.urlopen(req, timeout=180) as resp:
                    payload = resp.read()
                    if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                        import gzip

                        payload = gzip.decompress(payload)
                    return resp.status, payload, resp.headers.get("Content-Type", "application/json")
            except urllib.error.HTTPError as exc:
                payload = exc.read()
                if exc.code in (402, 429) and attempt < max_retries:
                    delay = min_interval
                    try:
                        msg = json.loads(payload.decode("utf-8", "replace"))
                        text = json.dumps(msg)
                        import re

                        m = re.search(r"Retry after (\d+)s", text)
                        if m:
                            delay = max(float(m.group(1)) + 2, 5.0)
                    except Exception:
                        pass
                    print(
                        f"[pacer] upstream {exc.code}; retry {attempt + 1}/{max_retries} after {delay:.0f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                    attempt += 1
                    # back off outside the lock's critical section timing:
                    _last_call = time.monotonic() - min_interval + delay
                    continue
                return exc.code, payload, exc.headers.get("Content-Type", "application/json") if exc.headers else "application/json"
            except Exception as exc:  # connection reset, IncompleteRead, timeout...
                if attempt < max_retries:
                    delay = min_interval
                    print(
                        f"[pacer] upstream error {type(exc).__name__}: {exc}; "
                        f"retry {attempt + 1}/{max_retries} after {delay:.0f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                    attempt += 1
                    _last_call = time.monotonic() - min_interval + delay
                    continue
                body = json.dumps(
                    {"error": {"message": f"pacer upstream failure: {exc}", "type": "pacer_error"}}
                ).encode()
                return 502, body, "application/json"


def make_handler(min_interval: float, max_retries: int):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quieter logging
            print(f"[pacer] {self.command} {self.path}", file=sys.stderr, flush=True)

        def _handle(self, method: str):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                status, payload, ctype = _upstream(
                    method, self.path, body, dict(self.headers), min_interval, max_retries
                )
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass  # client went away mid-response; nothing useful to do

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--min-interval", type=float, default=46.0,
                        help="Minimum seconds between upstream requests")
    parser.add_argument("--max-retries", type=int, default=8)
    args = parser.parse_args()
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.port), make_handler(args.min_interval, args.max_retries)
    )
    print(f"[pacer] listening on http://127.0.0.1:{args.port} -> {UPSTREAM} "
          f"(min interval {args.min_interval}s)", file=sys.stderr, flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
