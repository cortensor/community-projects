"""Deterministic local Cortensor Router v2 & Portal HTTP simulator for reproducible PoI/SLA probes."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any, Literal

RouterSimProfile = Literal[
    "healthy",
    "poi_drift",
    "empty_urn_timeout",
    "sla_degraded",
]

SIMULATOR_PROFILES: dict[str, str] = {
    "healthy": "Fast, deterministic PoI-aligned miner consensus across all redundant rounds.",
    "poi_drift": "Divergent/Byzantine miner outputs across rounds causing PoI cosine similarity < 0.50.",
    "empty_urn_timeout": "Intermittent EMPTY_URN_CONTENT HTTP 502 responses simulating off-chain URN fetch stalls.",
    "sla_degraded": "Consistent PoI responses with injected tail latency breaching SLA p95 thresholds.",
}

_POI_DRIFT_RESPONSES = (
    "Consensus verified: Cortensor session 7 precommit window 300s is healthy with 4 active miners.",
    "Error rollback: incompatible CUDA kernel version detected on node 91, aborting shard allocation.",
    "Arbitrary weather bulletin: coastal wind gusts reaching 42 knots across northern maritime sector.",
    "Unrelated SQL dump: SELECT count(*) FROM ledger_blocks WHERE epoch = 144201;",
)

_HEALTHY_RESPONSES = (
    "Cortensor Router v2 PoI check OK: session active, miner quorum verified, deterministic digest ready.",
    "Cortensor Router v2 PoI check OK: session active, miner quorum verified, deterministic digest ready.",
    "Cortensor Router v2 PoI check OK: session active, miner quorum verified, deterministic digest ready.",
)


class CortensorRouterSimulator:
    """Thread-safe local HTTP server emulating Cortensor Router v2 (/api/v2/completions) & Portal (/v1)."""

    def __init__(
        self,
        *,
        profile: RouterSimProfile = "healthy",
        host: str = "127.0.0.1",
        port: int = 0,
        degraded_delay_ms: float = 180.0,
    ) -> None:
        if profile not in SIMULATOR_PROFILES:
            raise ValueError(
                f"Unknown simulator profile {profile!r}. Valid: {sorted(SIMULATOR_PROFILES)}"
            )
        self.profile: RouterSimProfile = profile
        self.host = host
        self.degraded_delay_ms = degraded_delay_ms
        self._lock = threading.Lock()
        self._request_counter = 0
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = port

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def completions_url(self) -> str:
        return f"{self.base_url}/api/v2/completions"

    @property
    def portal_v1_url(self) -> str:
        return f"{self.base_url}/v1"

    def _next_index(self) -> int:
        with self._lock:
            idx = self._request_counter
            self._request_counter += 1
            return idx

    def start(self) -> "CortensorRouterSimulator":
        sim = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                if self.path in {"/health", "/api/v2/health"}:
                    self._send_json(
                        200,
                        {
                            "status": "ok" if sim.profile != "empty_urn_timeout" else "degraded",
                            "profile": sim.profile,
                            "router": "cordoctor-local-cortensor-sim/0.2.0",
                        },
                    )
                    return
                if self.path in {"/v1/models", "/models"}:
                    self._send_json(
                        200,
                        {
                            "object": "list",
                            "data": [
                                {"id": "gpt-oss-20b", "object": "model", "owned_by": "cortensor-sim"}
                            ],
                        },
                    )
                    return
                self._send_json(404, {"error": f"Unknown path {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    req_json = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError:
                    req_json = {}

                idx = sim._next_index()
                model = str(req_json.get("model") or "gpt-oss-20b")
                session_id = req_json.get("session_id", 7)

                if sim.profile == "sla_degraded":
                    delay_s = (sim.degraded_delay_ms / 1000.0) * (1.0 + (idx % 3) * 0.5)
                    time.sleep(delay_s)

                if sim.profile == "empty_urn_timeout" and idx % 2 == 1:
                    self._send_json(
                        502,
                        {
                            "error": {
                                "code": "EMPTY_URN_CONTENT",
                                "message": "Miner off-chain URN payload fetch returned empty content",
                                "attempt": idx + 1,
                            }
                        },
                    )
                    return

                if sim.profile == "poi_drift":
                    text = _POI_DRIFT_RESPONSES[idx % len(_POI_DRIFT_RESPONSES)]
                    miner_id = f"0xMINER_{idx + 1:02d}A9"
                else:
                    text = _HEALTHY_RESPONSES[idx % len(_HEALTHY_RESPONSES)]
                    miner_id = f"0xMINER_QUORUM_{idx + 1:02d}"

                if self.path.startswith("/api/v2/completions"):
                    self._send_json(
                        200,
                        {
                            "id": f"cor-sim-{idx + 1:04d}",
                            "object": "text_completion",
                            "model": model,
                            "session_id": session_id,
                            "miner_id": miner_id,
                            "choices": [{"index": 0, "text": text, "finish_reason": "stop"}],
                            "usage": {
                                "prompt_tokens": 24,
                                "completion_tokens": len(text.split()),
                                "total_tokens": 24 + len(text.split()),
                            },
                        },
                    )
                    return

                if self.path.startswith("/v1/chat/completions"):
                    self._send_json(
                        200,
                        {
                            "id": f"chatcmpl-sim-{idx + 1:04d}",
                            "object": "chat.completion",
                            "model": model,
                            "miner_id": miner_id,
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {"role": "assistant", "content": text},
                                    "finish_reason": "stop",
                                }
                            ],
                            "usage": {
                                "prompt_tokens": 24,
                                "completion_tokens": len(text.split()),
                                "total_tokens": 24 + len(text.split()),
                            },
                        },
                    )
                    return

                self._send_json(404, {"error": f"Unsupported endpoint {self.path}"})

        self._server = ThreadingHTTPServer((self.host, self.port), _Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name=f"cordoctor-sim-{self.profile}",
            daemon=True,
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "CortensorRouterSimulator":
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()
