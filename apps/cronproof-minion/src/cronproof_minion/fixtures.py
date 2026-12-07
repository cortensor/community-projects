"""Deterministic local HTTP endpoint fixtures modeling real Cortensor & agentic-ops failures."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .models import ProbeTarget

SCENARIOS = ("healthy", "silent-failure", "stale-duplicate-cl", "rate-limited")


class _FixtureHandler(BaseHTTPRequestHandler):
    rate_limit_hits: int = 0
    rate_limit_lock = threading.Lock()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _dispatch(self, *, head_only: bool) -> None:
        now = datetime.now(timezone.utc)

        if self.path == "/health/healthy":
            body = json.dumps(
                {
                    "status": "ok",
                    "miners": 12,
                    "router_version": "0.4.2-cortensor",
                    "consensus_quorum": 0.96,
                    "updated_at": now.isoformat(),
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        if self.path == "/health/silent-failure":
            # Classic silent failure: HTTP 200 OK with literal text/plain "OK" instead of JSON
            body = b"OK\r\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        if self.path == "/health/stale-duplicate-cl":
            # HTTP 200 valid JSON, BUT stale by 72h AND sends duplicate Content-Length on HEAD
            # (exercises OpenMinion bug #1025 safely!)
            stale_ts = (now - timedelta(hours=72)).isoformat()
            body = json.dumps(
                {
                    "status": "ok",
                    "miners": 0,
                    "router_version": "0.4.1-cortensor",
                    "updated_at": stale_ts,
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if head_only:
                # Proxy-merged duplicate Content-Length triggers ValueError in OpenMinion 0.1.25 fetch.head (#1025)
                self.send_header("Content-Length", f"{len(body)}, {len(body)}")
            else:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        if self.path == "/health/rate-limited":
            # First request returns transient HTTP 429; second request succeeds to prove CronScheduler retry
            with _FixtureHandler.rate_limit_lock:
                _FixtureHandler.rate_limit_hits += 1
                hit = _FixtureHandler.rate_limit_hits
            if hit <= 2:  # HEAD + GET on first attempt
                body = json.dumps(
                    {
                        "error": "rate_limited",
                        "retryable": True,
                        "retry_after_seconds": 1,
                    }
                ).encode("utf-8")
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "1")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)
                return

            body = json.dumps(
                {
                    "status": "ok",
                    "miners": 9,
                    "router_version": "0.4.2-cortensor",
                    "recovered_after_retry": True,
                    "updated_at": now.isoformat(),
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        self.send_response(404)
        self.send_header("Content-Type", "application/json")
        msg = b'{"error":"not_found"}'
        self.send_header("Content-Length", str(len(msg)))
        self.end_headers()
        if not head_only:
            self.wfile.write(msg)

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch(head_only=True)

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch(head_only=False)


class LocalFixtureServer:
    """Context manager running local endpoint fixtures on an ephemeral localhost port."""

    def __init__(self) -> None:
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("Fixture server is not running")
        host, port = self._server.server_address
        return f"http://{host}:{port}"

    def target_for(self, scenario: str) -> ProbeTarget:
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario {scenario!r}; expected one of {SCENARIOS}")
        return ProbeTarget(
            name=f"cortensor-router-{scenario}",
            url=f"{self.base_url}/health/{scenario}",
            expected_status=200,
            required_json_keys=["status", "miners", "updated_at"],
            max_latency_ms=3000,
            max_age_seconds=3600,
            allow_private_hosts=True,
        )

    def reset_rate_limit(self) -> None:
        with _FixtureHandler.rate_limit_lock:
            _FixtureHandler.rate_limit_hits = 0

    def __enter__(self) -> "LocalFixtureServer":
        self.reset_rate_limit()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="cronproof-fixture-http",
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
