"""Public Cortensor network signal collectors (Explorer, Dashboard backend, Portal)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from night_shift.config import NightShiftConfig
from night_shift.storage import record_snapshot, utc_now_iso
from night_shift.observability import capture_handled


@dataclass(frozen=True)
class CollectorResult:
    source: str
    endpoint: str
    collected_at: str
    status_code: int | None
    latency_ms: float
    ok: bool
    error: str | None
    metrics: dict[str, float]
    raw_summary: dict[str, Any]
    # First-attempt transport error that the one retry recovered from. Kept so a
    # recovered blip still reaches the run log and Sentry (as a warning).
    transient_error: str | None = None


# Transport-level failures that a public endpoint recovers from within seconds
# (one slow read, a dropped connection). One retry keeps a single blip from
# being recorded as a failed collection; a real outage still fails both tries.
_TRANSIENT_ERRORS = (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError)
TRANSIENT_RETRY_DELAY_SECONDS = 2.0


def _fetch_json(
    client: httpx.Client, url: str
) -> tuple[int | None, float, Any | None, str | None, str | None]:
    """GET url as JSON. Returns (status, latency_ms, data, error, transient_error).

    transient_error is set when the first try hit a transient transport error and
    the retry was made; latency covers both tries so slow upstreams stay visible.
    """
    t0 = time.perf_counter()
    transient_error: str | None = None
    try:
        try:
            response = client.get(url)
        except _TRANSIENT_ERRORS as first_exc:
            capture_handled(first_exc, "collectors.py:transient_first_try")
            transient_error = f"network_error: {type(first_exc).__name__}: {first_exc}"
            time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
            response = client.get(url)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        if response.status_code >= 400:
            return response.status_code, latency_ms, None, f"http_{response.status_code}", transient_error
        try:
            data = response.json()
        except ValueError as exc:
            capture_handled(exc, "collectors.py:40")
            return response.status_code, latency_ms, None, f"malformed_json: {exc}", transient_error
        return response.status_code, latency_ms, data, None, transient_error
    except httpx.HTTPError as exc:
        capture_handled(exc, "collectors.py:43")
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return None, latency_ms, None, f"network_error: {type(exc).__name__}: {exc}", transient_error


def parse_explorer_stats(data: Any) -> dict[str, float]:
    if not isinstance(data, dict):
        raise ValueError("explorer stats payload must be a JSON object")
    metrics: dict[str, float] = {}
    if data.get("average_block_time") is not None:
        metrics["explorer.average_block_time_ms"] = float(data["average_block_time"])
    for key, metric in (
        ("total_blocks", "explorer.total_blocks"),
        ("total_transactions", "explorer.total_transactions"),
        ("transactions_today", "explorer.transactions_today"),
        ("total_addresses", "explorer.total_addresses"),
        ("network_utilization_percentage", "explorer.network_utilization_pct"),
        ("gas_used_today", "explorer.gas_used_today"),
    ):
        if data.get(key) is not None:
            metrics[metric] = float(data[key])
    gas_prices = data.get("gas_prices")
    if isinstance(gas_prices, dict) and gas_prices.get("average") is not None:
        metrics["explorer.gas_price_average"] = float(gas_prices["average"])
    if not metrics:
        raise ValueError("explorer stats payload contained no recognized metrics")
    return metrics


def parse_explorer_blocks(data: Any) -> dict[str, float]:
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("explorer blocks payload must contain an items list")
    items = data["items"]
    if not items:
        raise ValueError("explorer blocks items list is empty")
    latest = items[0]
    if not isinstance(latest, dict) or "height" not in latest:
        raise ValueError("latest block missing height")
    metrics = {
        "explorer.latest_block_height": float(latest["height"]),
        "explorer.latest_block_tx_count": float(latest.get("transactions_count") or 0),
    }
    if latest.get("gas_used") is not None:
        metrics["explorer.latest_block_gas_used"] = float(latest["gas_used"])
    return metrics


def parse_dashboard_active_nodes(data: Any) -> dict[str, float]:
    if not isinstance(data, dict):
        raise ValueError("active-nodes-count payload must be a JSON object")
    metrics: dict[str, float] = {}
    for window in ("5", "10", "15", "30", "60", "180", "360", "720", "1440"):
        if window in data and data[window] is not None:
            metrics[f"dashboard.active_nodes_{window}m"] = float(data[window])
    if not metrics:
        raise ValueError("active-nodes-count payload contained no window counts")
    return metrics


def parse_dashboard_active_nodes_stats(data: Any) -> dict[str, float]:
    if not isinstance(data, dict):
        raise ValueError("active-nodes-stats payload must be a JSON object")
    numeric_keys = [k for k in data.keys() if str(k).isdigit()]
    if not numeric_keys:
        raise ValueError("active-nodes-stats payload contained no timestamp keys")
    latest_key = max(numeric_keys, key=lambda k: int(k))
    return {"dashboard.latest_active_nodes_series": float(data[latest_key])}


def parse_dashboard_node_versions(data: Any) -> dict[str, float]:
    if not isinstance(data, dict):
        raise ValueError("all-node-version-summary payload must be a JSON object")
    meta = data.get("metadata") or {}
    nodes = data.get("nodes") or {}
    if not isinstance(meta, dict) or not isinstance(nodes, dict):
        raise ValueError("all-node-version-summary missing metadata/nodes")
    versions = {
        str(info.get("latestVersion"))
        for info in nodes.values()
        if isinstance(info, dict) and info.get("latestVersion")
    }
    metrics: dict[str, float] = {
        "dashboard.total_nodes_registered": float(meta.get("totalNodes", len(nodes))),
        "dashboard.distinct_node_versions": float(len(versions)),
    }
    if meta.get("queryTime") is not None:
        metrics["dashboard.node_version_query_time_s"] = float(meta["queryTime"])
    return metrics


def parse_portal_health(data: Any) -> dict[str, float]:
    if not isinstance(data, dict) or "status" not in data:
        raise ValueError("portal health payload must be a JSON object with status")
    healthy = (
        1.0
        if data.get("status") == "ok" and data.get("maintenance_mode", "off") == "off"
        else 0.0
    )
    metrics: dict[str, float] = {"portal.healthy": healthy}
    router_cap = data.get("router_capacity")
    if isinstance(router_cap, dict) and router_cap.get("tracked_session_count") is not None:
        metrics["portal.tracked_sessions"] = float(router_cap["tracked_session_count"])
    models = data.get("models")
    if isinstance(models, list):
        active_pools = 0
        total_sessions = 0
        for item in models:
            if not isinstance(item, dict):
                continue
            alias = str(item.get("alias") or "").strip()
            sess_count = int(item.get("session_count") or 0)
            total_sessions += sess_count
            if item.get("capacity_state") == "active_capacity":
                active_pools += 1
            if alias:
                metrics[f"portal.model.{alias}.sessions"] = float(sess_count)
        metrics["portal.active_model_pools"] = float(active_pools)
        metrics["portal.total_model_sessions"] = float(total_sessions)
    return metrics


def _run_single(
    client: httpx.Client,
    db_path: Path,
    *,
    source: str,
    endpoint: str,
    parser: Any,
) -> CollectorResult:
    collected_at = utc_now_iso()
    status_code, latency_ms, data, fetch_err, transient_err = _fetch_json(client, endpoint)
    if fetch_err is not None:
        record_snapshot(
            db_path,
            collected_at=collected_at,
            source=source,
            endpoint=endpoint,
            status_code=status_code,
            latency_ms=latency_ms,
            ok=False,
            error=fetch_err,
            raw_payload=None,
            metrics=None,
        )
        return CollectorResult(
            source=source,
            endpoint=endpoint,
            collected_at=collected_at,
            status_code=status_code,
            latency_ms=latency_ms,
            ok=False,
            error=fetch_err,
            metrics={},
            raw_summary={},
            transient_error=transient_err,
        )

    try:
        metrics = parser(data)
    except (ValueError, TypeError, KeyError) as exc:
        capture_handled(exc, "collectors.py:201")
        err_msg = f"parse_error: {exc}"
        record_snapshot(
            db_path,
            collected_at=collected_at,
            source=source,
            endpoint=endpoint,
            status_code=status_code,
            latency_ms=latency_ms,
            ok=False,
            error=err_msg,
            raw_payload=data,
            metrics=None,
        )
        return CollectorResult(
            source=source,
            endpoint=endpoint,
            collected_at=collected_at,
            status_code=status_code,
            latency_ms=latency_ms,
            ok=False,
            error=err_msg,
            metrics={},
            raw_summary={},
            transient_error=transient_err,
        )

    record_snapshot(
        db_path,
        collected_at=collected_at,
        source=source,
        endpoint=endpoint,
        status_code=status_code,
        latency_ms=latency_ms,
        ok=True,
        error=None,
        raw_payload=data,
        metrics=metrics,
    )
    return CollectorResult(
        source=source,
        endpoint=endpoint,
        collected_at=collected_at,
        status_code=status_code,
        latency_ms=latency_ms,
        ok=True,
        error=None,
        metrics=metrics,
        raw_summary={"metric_count": len(metrics)},
        transient_error=transient_err,
    )


def run_all_collectors(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    client: httpx.Client | None = None,
) -> list[CollectorResult]:
    target_db = db_path or config.db_path
    targets = [
        ("explorer_stats", f"{config.explorer_base_url.rstrip('/')}/api/v2/stats", parse_explorer_stats),
        ("explorer_blocks", f"{config.explorer_base_url.rstrip('/')}/api/v2/blocks", parse_explorer_blocks),
        ("dashboard_active_nodes", f"{config.dashboard_base_url.rstrip('/')}/active-nodes-count", parse_dashboard_active_nodes),
        ("dashboard_active_nodes_stats", f"{config.dashboard_base_url.rstrip('/')}/active-nodes-stats", parse_dashboard_active_nodes_stats),
        ("dashboard_node_versions", f"{config.dashboard_base_url.rstrip('/')}/all-node-version-summary", parse_dashboard_node_versions),
        ("portal_health", config.portal_health_url, parse_portal_health),
    ]
    own_client = client is None
    active_client = client or httpx.Client(timeout=15.0)
    try:
        return [
            _run_single(
                active_client,
                target_db,
                source=source,
                endpoint=endpoint,
                parser=parser,
            )
            for source, endpoint, parser in targets
        ]
    finally:
        if own_client:
            active_client.close()
