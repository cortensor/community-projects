#!/usr/bin/env python3
"""Tiny local relay for OpenAI-compatible gateways that need an extra header.

Some internal gateways (for example a university or lab relay) accept an
OpenAI-compatible `/v1/chat/completions` request but also require a second
header such as `X-Relay-Token`. OpenMinion's `openai` provider sends only
`Authorization`, so this proxy sits on 127.0.0.1 and adds the extra header
before forwarding the request upstream.

Environment:
  RELAY_UPSTREAM_URL   upstream base URL, e.g. https://relay.example.net
  RELAY_UPSTREAM_TOKEN value of the extra header (optional)
  RELAY_HEADER_NAME    extra header name (default: X-Relay-Token)
  RELAY_UPSTREAM_KEY   real upstream API key (optional; falls back to the
                       Authorization header the client sent)
  RELAY_INSECURE_TLS   "1" to skip certificate verification (self-signed hosts)
  RELAY_LOG            path to a JSONL request log (optional)

Usage:
  python scripts/relay_proxy.py --port 8765

Then point an OpenMinion agent profile at http://127.0.0.1:8765/v1 with any
non-empty api_key (for example PREFLIGHT_LOCAL_KEY=local-relay).
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM = ""
UPSTREAM_TOKEN = ""
HEADER_NAME = "X-Relay-Token"
UPSTREAM_KEY = ""
SSL_CONTEXT = None
LOG_PATH: Path | None = None
_LOG_LOCK = threading.Lock()


def _log(entry: dict) -> None:
    if LOG_PATH is None:
        return
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with _LOG_LOCK:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


class RelayHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # keep stdout clean
        return

    def _upstream_headers(self, incoming) -> dict[str, str]:
        headers = {
            "Content-Type": incoming.get("Content-Type", "application/json"),
            "Accept": incoming.get("Accept", "application/json"),
            "Authorization": incoming.get("Authorization", "Bearer local"),
        }
        if UPSTREAM_KEY:
            headers["Authorization"] = f"Bearer {UPSTREAM_KEY}"
        if UPSTREAM_TOKEN:
            headers[HEADER_NAME] = UPSTREAM_TOKEN
        return headers

    def _forward(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length else None
        req = urllib.request.Request(
            UPSTREAM + self.path,
            data=body,
            headers=self._upstream_headers(self.headers),
            method=self.command,
        )
        try:
            response = urllib.request.urlopen(req, context=SSL_CONTEXT, timeout=600)
        except urllib.error.HTTPError as exc:
            data = exc.read()
            _log({"status": exc.code, "path": self.path, "body": data[:400].decode("utf-8", "replace")})
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        ctype = response.headers.get("Content-Type", "application/json")
        _log({"status": response.status, "path": self.path, "stream": "text/event-stream" in ctype})
        self.send_response(response.status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        if "text/event-stream" in ctype:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while True:
                chunk = response.read(4096)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        else:
            data = response.read()
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    do_GET = _forward
    do_POST = _forward


def main() -> int:
    global UPSTREAM, UPSTREAM_TOKEN, HEADER_NAME, UPSTREAM_KEY, SSL_CONTEXT, LOG_PATH
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    UPSTREAM = os.environ.get("RELAY_UPSTREAM_URL", "").rstrip("/")
    if not UPSTREAM:
        raise SystemExit("RELAY_UPSTREAM_URL is required")
    UPSTREAM_TOKEN = os.environ.get("RELAY_UPSTREAM_TOKEN", "")
    HEADER_NAME = os.environ.get("RELAY_HEADER_NAME", "X-Relay-Token")
    UPSTREAM_KEY = os.environ.get("RELAY_UPSTREAM_KEY", "")
    if os.environ.get("RELAY_INSECURE_TLS") == "1":
        SSL_CONTEXT = ssl._create_unverified_context()
    log = os.environ.get("RELAY_LOG", "")
    LOG_PATH = Path(log) if log else None

    server = http.server.ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"relay_proxy listening on http://{args.host}:{args.port} -> {UPSTREAM}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
