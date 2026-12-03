#!/usr/bin/env python3
"""OpenAI-compatible throttle + cache proxy for a free-tier model endpoint.

Why this exists
---------------
The anonymous Pollinations text tier allows one reply every 45 seconds per IP.
OpenMinion issues several model calls per turn (plan -> tool calls -> answer ->
fact extraction), so a direct connection fails with HTTP 402 on the second call.
This proxy sits in front of the upstream and:

* serialises distinct upstream requests to one every ``--min-interval`` seconds,
* caches identical requests for ``--cache-ttl`` seconds (debate/retry safe),
* records every upstream call as JSONL so a run can be audited afterwards.

It is deliberately small, standard-library only, and provider agnostic: point
``--upstream`` at any OpenAI-compatible /chat/completions endpoint.

Usage
-----
    python tools/pollinations_proxy.py --port 8765 &
    export OPENAI_BASE_URL=http://127.0.0.1:8765/v1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM = "https://text.pollinations.ai/openai"


class UpstreamThrottle:
    def __init__(
        self,
        upstream: str,
        *,
        min_interval: float,
        cache_ttl: float,
        timeout: float,
        log_path: Path,
        dump_dir: Path | None = None,
    ) -> None:
        self.upstream = upstream
        self.min_interval = min_interval
        self.cache_ttl = cache_ttl
        self.timeout = timeout
        self.log_path = log_path
        self.dump_dir = dump_dir
        if dump_dir is not None:
            dump_dir.mkdir(parents=True, exist_ok=True)
        self._dump_index = 0
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._cache: dict[str, tuple[float, bytes]] = {}
        log_path.parent.mkdir(parents=True, exist_ok=True)

    # -- cache ---------------------------------------------------------
    def _cache_key(self, payload: dict[str, Any]) -> str:
        canonical = {
            "model": payload.get("model"),
            "messages": payload.get("messages"),
            "tools": payload.get("tools"),
            "tool_choice": payload.get("tool_choice"),
            "temperature": payload.get("temperature"),
            "max_tokens": payload.get("max_tokens"),
        }
        raw = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _cache_get(self, key: str) -> bytes | None:
        hit = self._cache.get(key)
        if hit is None:
            return None
        stored_at, body = hit
        if time.monotonic() - stored_at > self.cache_ttl:
            self._cache.pop(key, None)
            return None
        return body

    # -- upstream ------------------------------------------------------
    def _log(self, record: dict[str, Any]) -> None:
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def complete(self, payload: dict[str, Any]) -> tuple[bytes, int, dict[str, Any]]:
        key = self._cache_key(payload)
        cached = self._cache_get(key)
        if cached is not None:
            self._log({"ts": time.time(), "event": "cache_hit", "key": key[:12]})
            return cached, 200, {"x-issue-radar-cache": "hit"}

        with self._lock:
            cached = self._cache_get(key)  # another thread may have filled it
            if cached is not None:
                return cached, 200, {"x-issue-radar-cache": "hit"}
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                self._log(
                    {"ts": time.time(), "event": "throttle_wait", "seconds": round(wait, 1)}
                )
                time.sleep(wait)
            if self.dump_dir is not None:
                self._dump_index += 1
                (self.dump_dir / f"req-{self._dump_index:03d}.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            started = time.monotonic()
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request = urllib.request.Request(
                self.upstream,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "issue-radar/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    status = response.status
                    data = response.read()
            except urllib.error.HTTPError as exc:  # keep upstream status/body
                status = exc.code
                data = exc.read()
            finally:
                self._last_call = time.monotonic()
            elapsed = round(time.monotonic() - started, 2)
            self._log(
                {
                    "ts": time.time(),
                    "event": "upstream",
                    "status": status,
                    "seconds": elapsed,
                    "model": payload.get("model"),
                    "messages": len(payload.get("messages") or []),
                    "tools": len(payload.get("tools") or []),
                    "bytes": len(data),
                }
            )
            if status == 200:
                self._cache[key] = (time.monotonic(), data)
            if self.dump_dir is not None:
                (self.dump_dir / f"req-{self._dump_index:03d}.resp.json").write_bytes(data)
            return data, status, {"x-issue-radar-upstream-seconds": str(elapsed)}

    def models(self) -> bytes:
        payload = {
            "object": "list",
            "data": [
                {"id": "openai-fast", "object": "model", "owned_by": "pollinations"},
                {"id": "gpt-oss-20b", "object": "model", "owned_by": "pollinations"},
            ],
        }
        return json.dumps(payload).encode("utf-8")


def build_handler(throttle: UpstreamThrottle) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
            return  # silence default stderr logging

        def _send(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.rstrip("/").endswith("/v1/models"):
                self._send(200, throttle.models())
                return
            if self.path.rstrip("/").endswith("/health"):
                self._send(200, b'{"ok": true}')
                return
            self._send(404, b'{"error": {"message": "not found"}}')

        def do_POST(self) -> None:  # noqa: N802
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._send(404, b'{"error": {"message": "not found"}}')
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                self._send(400, b'{"error": {"message": "invalid json"}}')
                return
            try:
                data, status, headers = throttle.complete(payload)
            except Exception as exc:  # network failure: report as 502
                message = json.dumps({"error": {"message": f"proxy failure: {exc}"}})
                self._send(502, message.encode("utf-8"))
                return
            self._send(status, data, headers)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    parser.add_argument("--min-interval", type=float, default=46.0)
    parser.add_argument("--cache-ttl", type=float, default=3600.0)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--log", default="var/provider-calls.jsonl")
    parser.add_argument("--dump-dir", default=None, help="write each request JSON here")
    args = parser.parse_args()

    throttle = UpstreamThrottle(
        args.upstream,
        min_interval=args.min_interval,
        cache_ttl=args.cache_ttl,
        timeout=args.timeout,
        log_path=Path(args.log),
        dump_dir=Path(args.dump_dir) if args.dump_dir else None,
    )
    server = ThreadingHTTPServer((args.host, args.port), build_handler(throttle))
    print(f"proxy on http://{args.host}:{args.port}/v1 -> {args.upstream}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
