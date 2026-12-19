"""A model provider that fails on purpose: an OpenAI-compatible endpoint whose failures and
latency follow either a fixed rate or the hours of a real stats file.

Replay mode reads Cortensor's public Portal statistics (hourly requests, failures and
latency percentiles). Simulated hour h behaves like the h-th hour that had traffic: a
request fails with that hour's failed/total share, and takes a time drawn from a lognormal
curve through that hour's p50 and p95. Hours with no traffic say nothing and are left out.

What the file cannot tell us, and what is assumed: a failed request takes as long as a
successful one; requests fail independently within an hour; the week repeats.

Every decision comes from the seed and the request's number, so a run can be repeated.
"""

from __future__ import annotations

import json
import math
import random
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from outlast.clock import Clock


@dataclass(frozen=True)
class Hour:
    fail_rate: float
    p50: float  # seconds
    p95: float


def load_replay(path: str | Path) -> list[Hour]:
    data = json.loads(Path(path).read_text())
    latency = {b["bucket_start"]: b for b in data["charts"]["latency"]["series"]}
    overall = data["summary"]
    hours = []
    for bucket in data["charts"]["requests"]["series"]:
        if not bucket["total"]:
            continue
        lat = latency.get(bucket["bucket_start"]) or {}
        p50 = (lat.get("p50_latency_ms") or overall["p50_latency_ms"]) / 1000.0
        p95 = (lat.get("p95_latency_ms") or overall["p95_latency_ms"]) / 1000.0
        hours.append(Hour(bucket["failed"] / bucket["total"], p50, max(p50, p95)))
    if not hours:
        raise ValueError(f"{path}: no hour with traffic")
    return hours


class FlakyProvider:
    def __init__(
        self,
        *,
        seed: int,
        clock: Clock,
        fail_rate: float | None = None,
        replay_path: str | Path | None = None,
        fixed_latency: tuple[float, float] = (2.0, 10.0),
        latency_cap: float = 900.0,
        port: int = 0,
    ) -> None:
        """Latencies are in seconds on `clock`. Give fail_rate or replay_path, not both."""
        if (fail_rate is None) == (replay_path is None):
            raise ValueError("give exactly one of fail_rate and replay_path")
        self.seed = seed
        self.clock = clock
        self.latency_cap = latency_cap
        if replay_path is not None:
            self.hours = load_replay(replay_path)
            self.mode = f"replay:{Path(replay_path).name}"
        else:
            self.hours = [Hour(float(fail_rate), fixed_latency[0], fixed_latency[1])]  # type: ignore[arg-type]
            self.mode = f"fixed:{fail_rate}"
        self.requests = 0
        self.failures = 0
        self._lock = threading.Lock()
        self._started = clock.now()
        self._server = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"
        self._thread: threading.Thread | None = None

    def decide(self, n: int, hour: int) -> tuple[bool, float]:
        """(fails, latency in clock seconds) for request number n arriving in simulated hour."""
        spec = self.hours[hour % len(self.hours)]
        rng = random.Random(f"{self.seed}:{n}")
        fails = rng.random() < spec.fail_rate
        sigma = math.log(spec.p95 / spec.p50) / 1.645 if spec.p95 > spec.p50 else 0.0
        latency = spec.p50 * math.exp(sigma * rng.gauss(0.0, 1.0))
        return fails, min(latency, self.latency_cap)

    def hour(self) -> int:
        return int((self.clock.now() - self._started) // 3600)

    def start(self) -> FlakyProvider:
        self._started = self.clock.now()
        self._thread = threading.Thread(target=self._server.serve_forever, name="flaky-provider", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> FlakyProvider:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    def _handler(self):
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                with provider._lock:
                    n = provider.requests
                    provider.requests += 1
                fails, latency = provider.decide(n, provider.hour())
                if fails:
                    with provider._lock:
                        provider.failures += 1
                provider.clock.sleep(latency)
                if fails:
                    body, code = {"error": {"message": "simulated provider failure", "type": "bad_gateway"}}, 502
                else:
                    message = {"role": "assistant", "content": f"brief part {n}"}
                    body, code = {"id": f"sim-{n}", "object": "chat.completion", "model": "sim",
                                  "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}, 200
                raw = json.dumps(body).encode()
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass  # the caller gave up waiting

        return Handler
