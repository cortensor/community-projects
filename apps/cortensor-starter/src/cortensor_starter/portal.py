"""Cortensor Portal: public health numbers and an authenticated model list."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

PORTAL_API = "https://api.cortensor.app/v1"
STATUS_API = "https://api.cortensor.app/public/stats/summary"
ROUTER_ABOUT = "https://router1-m1.cortensor.app/api/v1/about"


@dataclass(frozen=True)
class PortalHealth:
    window: str
    requests: int
    completed: int
    success_rate: float
    p50_seconds: float
    p95_seconds: float
    state: str
    headline: str

    def line(self) -> str:
        return (
            f"{self.completed} of {self.requests} requests completed in {self.window} "
            f"({self.success_rate:.0%}), p50 {self.p50_seconds:.0f} s, p95 {self.p95_seconds:.0f} s"
            + (f", status: {self.headline}" if self.headline else "")
        )


def fetch_health(client: httpx.Client, window: str = "24h") -> PortalHealth:
    """Read Portal's public status API. No key needed."""
    response = client.get(STATUS_API, params={"range": window})
    response.raise_for_status()
    payload = response.json()
    summary = payload.get("summary", {})
    status = payload.get("status", {})
    return PortalHealth(
        window=str(payload.get("window", {}).get("range", window)),
        requests=int(summary.get("requests_total", 0)),
        completed=int(summary.get("requests_completed", 0)),
        success_rate=float(summary.get("success_rate", 0.0)),
        p50_seconds=float(summary.get("p50_latency_ms", 0.0)) / 1000,
        p95_seconds=float(summary.get("p95_latency_ms", 0.0)) / 1000,
        state=str(status.get("state", "")),
        headline=str(status.get("headline", "")),
    )


def chance_all_complete(success_rate: float, calls: int) -> float:
    """Chance that `calls` independent requests all complete at `success_rate`."""
    return max(0.0, min(1.0, success_rate)) ** max(0, calls)


@dataclass(frozen=True)
class PortalModels:
    models: list[str]
    request_id: str
    status_code: int


def list_models(client: httpx.Client, api_key: str) -> PortalModels:
    """List models your Portal key can use. Raises httpx.HTTPStatusError on 401 or 403."""
    response = client.get(f"{PORTAL_API}/models", headers={"Authorization": f"Bearer {api_key}"})
    request_id = response.headers.get("x-request-id", "")
    response.raise_for_status()
    data = response.json().get("data", [])
    return PortalModels(
        models=sorted(str(item.get("id", "")) for item in data if item.get("id")),
        request_id=request_id,
        status_code=response.status_code,
    )


@dataclass(frozen=True)
class RouterTrial:
    trial_enabled: bool
    max_requests: int | None
    window_seconds: int | None
    completion_session: int | None
    block_age_seconds: float | None
    chain_name: str

    def limit_line(self) -> str:
        if self.max_requests and self.window_seconds:
            return f"{self.max_requests} trial request(s) per {self.window_seconds // 60} min"
        return "trial limit not published"


def fetch_router_about(client: httpx.Client) -> RouterTrial:
    """Read the public router's /about: trial limits and chain freshness."""
    response = client.get(ROUTER_ABOUT)
    response.raise_for_status()
    payload = response.json()
    limits = payload.get("trial_limits") or {}
    defaults = payload.get("trial_session_defaults") or {}
    info = payload.get("additional_info") or {}
    chain = info.get("chain") or {}
    network = info.get("network") or {}
    block_age = chain.get("latest_block_age_seconds")
    return RouterTrial(
        trial_enabled=bool(payload.get("trial_enabled", False)),
        max_requests=_as_int(limits.get("max_requests")),
        window_seconds=_as_int(limits.get("window_seconds")),
        completion_session=_as_int(defaults.get("completion")),
        block_age_seconds=float(block_age) if isinstance(block_age, (int, float)) else None,
        chain_name=str(network.get("name", "")),
    )


def _as_int(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
