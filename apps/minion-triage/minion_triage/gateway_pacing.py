"""A pacing proxy for free OpenAI-compatible gateways.

Why this exists
---------------
The demo backend is a free, key-less OpenAI-compatible gateway that allows one
reply every 45 seconds per IP. OpenMinion retries a failed provider request on
its own schedule and does not read the upstream ``Retry-After`` value, so an
agent turn that needs four provider calls burns its whole retry budget inside
twelve seconds and dies (see docs/BUILDING_BLOCKS.md, finding F-04).

This module sits between OpenMinion and the gateway, spaces requests to the
published limit, honours ``Retry-After`` when the gateway still refuses, and
records one JSON line per request. It is a demo aid for key-less runs only:
a paid key, a local Ollama model, or Cortensor Portal needs no pacing.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = "https://text.pollinations.ai/openai"
MIN_INTERVAL_SECONDS = 46.0


class Pacer:
    def __init__(self, interval: float = MIN_INTERVAL_SECONDS, log_path: Path | None = None) -> None:
        self.interval = interval
        self.lock = threading.Lock()
        self.last_call = 0.0
        self.log_path = log_path
        self.records: list[dict] = []

    def wait_turn(self) -> None:
        with self.lock:
            now = time.monotonic()
            wait = self.last_call + self.interval - now
            if wait > 0:
                time.sleep(wait)
            self.last_call = time.monotonic()

    def record(self, entry: dict) -> None:
        self.records.append(entry)
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _retry_after(payload: bytes) -> float:
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        return 30.0
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        for key in ("retry_after", "retry-after"):
            if isinstance(error.get(key), (int, float)):
                return float(error[key])
        message = str(error.get("message") or "")
        marker = "Retry after "
        if marker in message:
            tail = message.split(marker, 1)[1]
            digits = ""
            for char in tail:
                if char.isdigit():
                    digits += char
                else:
                    break
            if digits:
                return float(digits)
    return 30.0


def build_handler(pacer: Pacer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep stdout clean for the agent output
            return

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            entry: dict = {"at": time.strftime("%H:%M:%S"), "path": self.path, "chars": len(raw)}
            payload = b""
            status = 599
            for attempt in range(3):
                pacer.wait_turn()
                request = urllib.request.Request(
                    UPSTREAM,
                    data=raw,
                    method="POST",
                    headers={"Content-Type": "application/json", "Authorization": "Bearer paced"},
                )
                try:
                    with urllib.request.urlopen(request, timeout=180) as response:
                        payload = response.read()
                        status = response.status
                except urllib.error.HTTPError as exc:
                    payload = exc.read()
                    status = exc.code
                entry.setdefault("attempts", []).append(status)
                if status == 200:
                    break
                if status in (402, 429):
                    backoff = _retry_after(payload) + 1.0
                    entry["backoff"] = backoff
                    time.sleep(backoff)
                    continue
                break
            entry["status"] = status
            pacer.record(entry)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):  # noqa: N802
            body = json.dumps({"data": [{"id": "openai-fast", "object": "model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def start(port: int = 8097, log_path: Path | None = None) -> tuple[ThreadingHTTPServer, Pacer]:
    pacer = Pacer(log_path=log_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), build_handler(pacer))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, pacer
