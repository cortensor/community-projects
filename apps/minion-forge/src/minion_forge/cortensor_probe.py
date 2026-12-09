"""Read-only Cortensor public telemetry probe and forged-plugin APIRuntime evaluator."""

from __future__ import annotations

import ast
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import tempfile
import time
from typing import Any
import urllib.error
from urllib.parse import urlparse
import urllib.request

from minion_forge.config import redact_paths, redact_secrets
from minion_forge.exporter import export_plugin_bundle
from minion_forge.safety import _is_tool_decorator
from minion_forge.tools import activate_plugin_in_runtime_impl

DEFAULT_CORTENSOR_GATEWAY_URL = "https://api.cortensor.app"
DEFAULT_PROBE_RUN_ID = "forge-0e09bf989e"
DEFAULT_PROBE_SNAPSHOT_FILENAME = "cortensor_live_probe.json"
DEFAULT_PROBE_THRESHOLD_MS = 3000.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
LIMITATIONS_NOTE = (
    "Public read-only Cortensor production telemetry; no Portal inference key used. "
    "Gateway HTTP RTT is measured client-side and evaluated separately from aggregate 24h "
    "network telemetry (no p95-of-p95). Public endpoints may change."
)

HttpFetcher = Callable[[str], tuple[int, float, Any]]


class CortensorProbeError(ValueError):
    """Raised when Cortensor probe inputs, URLs, snapshots, or plugin evaluation fail."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _coerce_float(value: Any) -> float | None:
    if _is_finite_number(value):
        return round(float(value), 4)
    return None


def _coerce_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if _is_finite_number(value) and float(value).is_integer():
        return int(value)
    return None


def _sanitize_error_text(exc: BaseException) -> str:
    return redact_paths(redact_secrets(str(exc)))


def validate_gateway_url(gateway_url: str) -> str:
    """Validate and normalize a public HTTPS (or local loopback HTTP) Cortensor gateway URL."""
    raw = str(gateway_url or "").strip()
    if not raw:
        raise CortensorProbeError("Gateway URL must not be empty.")
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"https", "http"}:
        raise CortensorProbeError(f"Unsupported gateway URL scheme {parsed.scheme!r}; expected 'https'.")
    if parsed.username is not None or parsed.password is not None:
        raise CortensorProbeError("Gateway URL must not contain embedded credentials.")
    hostname = (parsed.hostname or "").lower()
    if not parsed.netloc or not hostname:
        raise CortensorProbeError("Gateway URL must include a valid hostname.")
    if parsed.query or parsed.fragment:
        raise CortensorProbeError("Gateway URL must not contain query parameters or fragments.")
    if scheme == "http" and hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise CortensorProbeError(
            "Plain HTTP is permitted only for local loopback tests; use HTTPS for remote gateways."
        )
    normalized_path = parsed.path.rstrip("/")
    return f"{scheme}://{parsed.netloc}{normalized_path}"


def _http_get_json(url: str, *, timeout: float) -> tuple[int, float, Any]:
    """Perform a single bounded read-only GET request and return (status, rtt_ms, decoded_json)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "MinionForge/0.3.1 (read-only telemetry probe)",
            "Accept": "application/json",
        },
        method="GET",
    )
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_bytes = resp.read(MAX_RESPONSE_BYTES + 1)
        rtt_ms = round((time.perf_counter() - started) * 1000.0, 2)
        status_code = int(getattr(resp, "status", None) or resp.getcode() or 200)
    if len(raw_bytes) > MAX_RESPONSE_BYTES:
        raise CortensorProbeError(f"Response from gateway exceeded {MAX_RESPONSE_BYTES} byte limit.")
    payload = json.loads(raw_bytes.decode("utf-8"))
    return status_code, rtt_ms, payload


def sanitize_health_payload(payload: Any) -> dict[str, Any]:
    """Extract strictly allowlisted public fields from Cortensor /health (never internal targets)."""
    if not isinstance(payload, dict):
        return {
            "service": "",
            "environment": "",
            "status": "unknown",
            "maintenance_mode": None,
            "models": [],
            "active_capacity_models": [],
            "no_pinned_capacity_models": [],
            "total_sessions": 0,
        }

    models_out: list[dict[str, Any]] = []
    active_models: list[str] = []
    no_pinned_models: list[str] = []
    total_sessions = 0

    raw_models = payload.get("models")
    if isinstance(raw_models, list):
        for entry in raw_models:
            if not isinstance(entry, dict):
                continue
            alias = str(entry.get("alias") or "").strip()
            router_pool = str(entry.get("router_pool") or "").strip()
            raw_routes = entry.get("routes")
            routes = [str(item) for item in raw_routes] if isinstance(raw_routes, list) else []
            session_count = _coerce_int(entry.get("session_count"))
            if session_count is None or session_count < 0:
                session_count = 0
            capacity_state = str(entry.get("capacity_state") or "unknown").strip()
            models_out.append(
                {
                    "alias": alias,
                    "router_pool": router_pool,
                    "routes": routes,
                    "session_count": session_count,
                    "capacity_state": capacity_state,
                }
            )
            total_sessions += session_count
            if alias:
                if capacity_state == "active_capacity":
                    active_models.append(alias)
                elif capacity_state == "no_pinned_capacity":
                    no_pinned_models.append(alias)

    maintenance_raw = payload.get("maintenance_mode")
    maintenance_mode = maintenance_raw if isinstance(maintenance_raw, bool) else None

    return {
        "service": str(payload.get("service") or ""),
        "environment": str(payload.get("environment") or ""),
        "status": str(payload.get("status") or "unknown"),
        "maintenance_mode": maintenance_mode,
        "models": models_out,
        "active_capacity_models": active_models,
        "no_pinned_capacity_models": no_pinned_models,
        "total_sessions": total_sessions,
    }


def sanitize_telemetry_payload(payload: Any) -> dict[str, Any]:
    """Extract allowlisted aggregate metrics and non-null latency buckets from /public/stats/summary."""
    if not isinstance(payload, dict):
        return {
            "generated_at": "",
            "window": "",
            "cache_state": "",
            "state": "unknown",
            "headline": "",
            "summary": {},
            "total_buckets": 0,
            "non_null_bucket_count": 0,
            "non_null_buckets": [],
        }

    status_block = payload.get("status") if isinstance(payload.get("status"), dict) else {}
    cache_block = payload.get("cache") if isinstance(payload.get("cache"), dict) else {}
    raw_summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}

    summary_out: dict[str, Any] = {}
    for key in (
        "requests_total",
        "requests_completed",
        "requests_failed",
        "success_rate",
        "p50_latency_ms",
        "p95_latency_ms",
        "avg_tokens_per_request",
    ):
        val = raw_summary.get(key)
        if _is_finite_number(val):
            summary_out[key] = _coerce_int(val) if key.startswith("requests_") and _coerce_int(val) is not None else round(float(val), 4)
        elif val is None and key in raw_summary:
            summary_out[key] = None

    raw_series: list[Any] = []
    charts = payload.get("charts")
    if isinstance(charts, dict) and isinstance(charts.get("latency"), dict):
        series_candidate = charts["latency"].get("series")
        if isinstance(series_candidate, list):
            raw_series = series_candidate

    non_null_buckets: list[dict[str, Any]] = []
    for bucket in raw_series:
        if not isinstance(bucket, dict):
            continue
        p95_val = _coerce_float(bucket.get("p95_latency_ms"))
        if p95_val is None:
            continue
        non_null_buckets.append(
            {
                "bucket_start": str(bucket.get("bucket_start") or ""),
                "p50_latency_ms": _coerce_float(bucket.get("p50_latency_ms")),
                "p95_latency_ms": p95_val,
            }
        )

    raw_window = payload.get("window")
    if isinstance(raw_window, dict):
        window_out: dict[str, Any] | str = {}
        for key in ("label", "range", "start", "end"):
            if key in raw_window and raw_window[key] is not None:
                window_out[key] = str(raw_window[key])
        bucket_minutes = _coerce_int(raw_window.get("bucket_minutes"))
        if bucket_minutes is not None:
            window_out["bucket_minutes"] = bucket_minutes
    else:
        window_out = str(raw_window or "")

    return {
        "generated_at": str(payload.get("generated_at") or ""),
        "window": window_out,
        "cache_state": str(cache_block.get("state") or ""),
        "state": str(status_block.get("state") or "unknown"),
        "headline": str(status_block.get("headline") or ""),
        "summary": summary_out,
        "total_buckets": len(raw_series),
        "non_null_bucket_count": len(non_null_buckets),
        "non_null_buckets": non_null_buckets,
    }


def _validate_timeout(timeout: float) -> float:
    if not _is_finite_number(timeout) or float(timeout) < 1.0 or float(timeout) > 30.0:
        raise CortensorProbeError(f"Timeout must be between 1.0 and 30.0 seconds, got {timeout!r}.")
    return float(timeout)


def _call_fetcher(
    fetcher: Callable[..., tuple[int, float, Any]],
    url: str,
    *,
    timeout: float,
) -> tuple[int, float, Any]:
    try:
        return fetcher(url, timeout=timeout)
    except TypeError:
        return fetcher(url)


def probe_gateway_health(
    *,
    gateway_url: str = DEFAULT_CORTENSOR_GATEWAY_URL,
    samples: int = 4,
    timeout: float = 10.0,
    fetcher: Callable[..., tuple[int, float, Any]] | None = None,
) -> dict[str, Any]:
    """Measure sequential client-side HTTP RTT samples against Cortensor /health."""
    base = validate_gateway_url(gateway_url)
    if not isinstance(samples, int) or isinstance(samples, bool) or not (1 <= samples <= 10):
        raise CortensorProbeError(f"Sample count must be an integer between 1 and 10, got {samples!r}.")
    safe_timeout = _validate_timeout(timeout)
    active_fetcher = _http_get_json if fetcher is None else fetcher
    health_url = f"{base}/health"

    rtt_ms: list[float] = []
    sample_details: list[dict[str, Any]] = []
    latest_health_data = sanitize_health_payload(None)
    http_status: int | None = None

    for idx in range(1, samples + 1):
        try:
            code, measured_rtt, payload = _call_fetcher(active_fetcher, health_url, timeout=safe_timeout)
            http_status = int(code)
            if int(code) == 200 and _is_finite_number(measured_rtt) and float(measured_rtt) >= 0.0:
                clean_rtt = round(float(measured_rtt), 2)
                rtt_ms.append(clean_rtt)
                latest_health_data = sanitize_health_payload(payload)
                sample_details.append({"sample": idx, "ok": True, "http_status": int(code), "rtt_ms": clean_rtt})
            else:
                sample_details.append(
                    {
                        "sample": idx,
                        "ok": False,
                        "http_status": int(code),
                        "error": f"Unexpected HTTP status {code}",
                    }
                )
        except (
            urllib.error.HTTPError,
            urllib.error.URLError,
            TimeoutError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            CortensorProbeError,
        ) as exc:
            err_code = getattr(exc, "code", None)
            if isinstance(err_code, int):
                http_status = err_code
            sample_details.append(
                {
                    "sample": idx,
                    "ok": False,
                    "http_status": err_code if isinstance(err_code, int) else None,
                    "error": _sanitize_error_text(exc),
                }
            )

    succeeded = len(rtt_ms)
    failed = samples - succeeded
    if succeeded == 0:
        latest_health_data["status"] = "unreachable"
    return {
        "url": health_url,
        "http_status": http_status,
        "samples_requested": samples,
        "samples_succeeded": succeeded,
        "samples_failed": failed,
        "rtt_ms": rtt_ms,
        "sample_details": sample_details,
        **latest_health_data,
    }


def probe_public_telemetry(
    *,
    gateway_url: str = DEFAULT_CORTENSOR_GATEWAY_URL,
    timeout: float = 10.0,
    fetcher: Callable[..., tuple[int, float, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch public read-only Cortensor aggregate telemetry from /public/stats/summary."""
    base = validate_gateway_url(gateway_url)
    safe_timeout = _validate_timeout(timeout)
    active_fetcher = _http_get_json if fetcher is None else fetcher
    stats_url = f"{base}/public/stats/summary"

    try:
        code, measured_rtt, payload = _call_fetcher(active_fetcher, stats_url, timeout=safe_timeout)
        status_code = int(code)
        probe_rtt = round(float(measured_rtt), 2) if _is_finite_number(measured_rtt) else None
        if status_code != 200:
            return {
                "url": stats_url,
                "ok": False,
                "http_status": status_code,
                "probe_rtt_ms": probe_rtt,
                "error": f"Unexpected HTTP status {status_code}",
                **sanitize_telemetry_payload(None),
            }
        return {
            "url": stats_url,
            "ok": True,
            "http_status": status_code,
            "probe_rtt_ms": probe_rtt,
            "error": None,
            **sanitize_telemetry_payload(payload),
        }
    except (
        urllib.error.HTTPError,
        urllib.error.URLError,
        TimeoutError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        CortensorProbeError,
    ) as exc:
        err_code = getattr(exc, "code", None)
        return {
            "url": stats_url,
            "ok": False,
            "http_status": err_code if isinstance(err_code, int) else None,
            "probe_rtt_ms": None,
            "error": _sanitize_error_text(exc),
            **sanitize_telemetry_payload(None),
        }


def _inspect_latency_tool_args(plugin_py_path: Path, slug: str) -> tuple[str, list[str]]:
    source = plugin_py_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
            _is_tool_decorator(dec)[0] for dec in node.decorator_list
        ):
            pos_args = [arg.arg for arg in (*node.args.posonlyargs, *node.args.args)]
            kw_args = [arg.arg for arg in node.args.kwonlyargs]
            return node.name, [*pos_args, *kw_args]
    raise CortensorProbeError(f"Exported plugin '{slug}' does not define an @tool function.")


def evaluate_rtt_with_forged_plugin(
    *,
    runs_dir: Path,
    run_id: str,
    rtt_ms: Sequence[float],
    probe_threshold_ms: float = DEFAULT_PROBE_THRESHOLD_MS,
    error_count: int = 0,
) -> dict[str, Any]:
    """Export a verified forged plugin cleanly and evaluate client-side RTTs inside a fresh APIRuntime."""
    if not _is_finite_number(probe_threshold_ms) or float(probe_threshold_ms) <= 0.0:
        raise CortensorProbeError(
            f"probe_threshold_ms must be a positive finite number, got {probe_threshold_ms!r}."
        )
    cleaned_rtts: list[float] = []
    for item in rtt_ms:
        if not _is_finite_number(item) or float(item) < 0.0:
            raise CortensorProbeError(f"Invalid RTT sample {item!r}; expected non-negative finite number.")
        cleaned_rtts.append(round(float(item), 2))

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_str:
        tmp_root = Path(tmp_str)
        export_summary = export_plugin_bundle(runs_dir=runs_dir, run_id=run_id, out_path=tmp_root)
        slug = str(export_summary["plugin_slug"])
        bundle_dir = Path(str(export_summary["bundle_dir"]))
        plugin_py = bundle_dir / f"{slug}.py"
        fn_name, arg_names = _inspect_latency_tool_args(plugin_py, slug)

        if "latencies" in arg_names:
            smoke_args: dict[str, Any] = {"latencies": cleaned_rtts}
            if "threshold_ms" in arg_names:
                smoke_args["threshold_ms"] = float(probe_threshold_ms)
        elif "latencies_ms" in arg_names:
            smoke_args = {"latencies_ms": cleaned_rtts}
            if "error_count" in arg_names:
                smoke_args["error_count"] = max(0, int(error_count))
        else:
            raise CortensorProbeError(
                f"Forged plugin '{slug}' tool '{fn_name}' expects {arg_names!r}, "
                "which does not accept 'latencies' or 'latencies_ms' RTT samples."
            )

        activation = activate_plugin_in_runtime_impl(
            plugin_root=str(tmp_root),
            plugin_slug=slug,
            smoke_args=smoke_args,
        )
        if not activation.get("ok") or not isinstance(activation.get("smoke_output"), dict):
            raise CortensorProbeError(
                f"APIRuntime activation failed for '{slug}': {activation.get('error') or 'no smoke output'}"
            )

        return {
            "run_id": str(export_summary["run_id"]),
            "plugin_slug": slug,
            "bundle_source": str(export_summary["source"]),
            "checksum": str(export_summary["checksum"]),
            "manifest_registered": bool(activation.get("manifest_registered")),
            "registered_tool": str(activation.get("smoke_tool") or ""),
            "input_label": f"{len(cleaned_rtts)}-sample client-side gateway HTTP RTT",
            "smoke_input": activation.get("smoke_input"),
            "smoke_output": activation.get("smoke_output"),
        }


def compute_host_verdict(
    *,
    health: dict[str, Any],
    telemetry: dict[str, Any],
    plugin_result: dict[str, Any],
) -> dict[str, Any]:
    """Compute separate Chain A (gateway RTT) and Chain B (public aggregate telemetry) verdicts."""
    succeeded = int(health.get("samples_succeeded") or 0)
    failed = int(health.get("samples_failed") or 0)
    smoke_output = plugin_result.get("smoke_output") if isinstance(plugin_result.get("smoke_output"), dict) else {}

    if succeeded == 0:
        gateway_status = "unreachable"
    elif failed > 0:
        gateway_status = "degraded"
    else:
        gateway_status = str(smoke_output.get("status") or "unknown").lower()

    if not telemetry.get("ok"):
        telemetry_status = "unavailable"
    else:
        state_lower = str(telemetry.get("state") or "").strip().lower()
        summary = telemetry.get("summary") if isinstance(telemetry.get("summary"), dict) else {}
        success_rate = summary.get("success_rate")
        if state_lower in {"incident", "outage", "down", "degraded", "partial_outage"}:
            telemetry_status = state_lower
        elif _is_finite_number(success_rate) and float(success_rate) < 0.95:
            telemetry_status = "degraded"
        elif state_lower in {"ok", "operational", "healthy"}:
            telemetry_status = state_lower
        else:
            telemetry_status = "unknown"

    no_pinned = health.get("no_pinned_capacity_models")
    capacity_warnings = [str(m) for m in no_pinned] if isinstance(no_pinned, list) else []

    return {
        "gateway_status": gateway_status,
        "telemetry_status": telemetry_status,
        "capacity_warnings": capacity_warnings,
        "chain_separation_note": (
            "Chain A feeds client-side /health HTTP RTT samples into the forged plugin inside APIRuntime; "
            "Chain B reports Cortensor /public/stats/summary aggregate telemetry at the host layer without p95-of-p95."
        ),
    }


def _refuse_symlink_path(target: Path, *, label: str) -> None:
    """Reject symlinks at the target path or any user-controlled ancestor directory."""
    if target.is_symlink():
        raise CortensorProbeError(f"Refusing symlink {label}: {target.name}")
    stop_dirs: set[Path] = set()
    for candidate in (Path.cwd(), Path.home(), Path(tempfile.gettempdir())):
        stop_dirs.add(candidate.absolute())
        try:
            stop_dirs.add(candidate.resolve())
        except OSError:
            pass
    for parent in target.absolute().parents:
        if parent == parent.parent or parent in stop_dirs:
            break
        if parent.is_symlink():
            raise CortensorProbeError(f"Refusing symlink ancestor for {label}: {parent.name}")


def _write_clean_snapshot(save_path: Path, report: dict[str, Any]) -> None:
    _refuse_symlink_path(save_path, label="snapshot destination")
    resolved_target = save_path.resolve()
    resolved_target.parent.mkdir(parents=True, exist_ok=True)
    resolved_target.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def run_cortensor_probe(
    *,
    runs_dir: Path,
    run_id: str = DEFAULT_PROBE_RUN_ID,
    gateway_url: str = DEFAULT_CORTENSOR_GATEWAY_URL,
    samples: int = 4,
    timeout: float = 10.0,
    probe_threshold_ms: float = DEFAULT_PROBE_THRESHOLD_MS,
    save_path: Path | None = None,
    fetcher: Callable[..., tuple[int, float, Any]] | None = None,
) -> dict[str, Any]:
    """Run live read-only Cortensor telemetry capture and evaluate gateway RTTs in APIRuntime."""
    base = validate_gateway_url(gateway_url)
    health = probe_gateway_health(
        gateway_url=base,
        samples=samples,
        timeout=timeout,
        fetcher=fetcher,
    )
    telemetry = probe_public_telemetry(
        gateway_url=base,
        timeout=timeout,
        fetcher=fetcher,
    )
    plugin_result = evaluate_rtt_with_forged_plugin(
        runs_dir=runs_dir,
        run_id=run_id,
        rtt_ms=health["rtt_ms"],
        probe_threshold_ms=probe_threshold_ms,
        error_count=health["samples_failed"],
    )
    host_verdict = compute_host_verdict(
        health=health,
        telemetry=telemetry,
        plugin_result=plugin_result,
    )

    report: dict[str, Any] = {
        "version": "0.3.1",
        "mode": "live_probe",
        "captured_at": _utc_now_iso(),
        "source_urls": {
            "health": health["url"],
            "public_stats_summary": telemetry["url"],
        },
        "health": health,
        "telemetry": telemetry,
        "plugin": plugin_result,
        "host_verdict": host_verdict,
        "limitations": LIMITATIONS_NOTE,
    }

    if save_path is not None:
        _write_clean_snapshot(save_path, report)
    return report


def replay_cortensor_probe_snapshot(
    *,
    snapshot_path: Path,
    runs_dir: Path,
    run_id: str | None = None,
    probe_threshold_ms: float | None = None,
) -> dict[str, Any]:
    """Replay a saved Cortensor probe snapshot completely offline through a fresh APIRuntime."""
    _refuse_symlink_path(snapshot_path, label="snapshot file")
    if not snapshot_path.exists() or not snapshot_path.is_file():
        raise CortensorProbeError(f"Cortensor probe snapshot not found: {snapshot_path.name}")
    try:
        raw_snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CortensorProbeError(f"Unreadable Cortensor snapshot '{snapshot_path.name}': {exc}") from exc

    if not isinstance(raw_snapshot, dict):
        raise CortensorProbeError("Cortensor snapshot JSON must be an object.")
    health = raw_snapshot.get("health")
    telemetry = raw_snapshot.get("telemetry")
    if not isinstance(health, dict) or not isinstance(telemetry, dict):
        raise CortensorProbeError("Cortensor snapshot must contain 'health' and 'telemetry' objects.")
    rtt_ms = health.get("rtt_ms")
    if not isinstance(rtt_ms, list):
        raise CortensorProbeError("Cortensor snapshot health.rtt_ms must be a list.")

    normalized_health = dict(health)
    if len(rtt_ms) == 0 or "samples_succeeded" not in normalized_health:
        normalized_health["samples_succeeded"] = len(rtt_ms)
    if int(normalized_health.get("samples_succeeded") or 0) == 0:
        normalized_health["samples_succeeded"] = 0
        normalized_health["status"] = "unreachable"

    recorded_plugin = raw_snapshot.get("plugin") if isinstance(raw_snapshot.get("plugin"), dict) else {}
    effective_run_id = run_id or str(recorded_plugin.get("run_id") or DEFAULT_PROBE_RUN_ID)
    threshold_to_use = probe_threshold_ms
    if threshold_to_use is None:
        smoke_in = recorded_plugin.get("smoke_input") if isinstance(recorded_plugin.get("smoke_input"), dict) else {}
        saved_threshold = smoke_in.get("threshold_ms")
        threshold_to_use = float(saved_threshold) if _is_finite_number(saved_threshold) else DEFAULT_PROBE_THRESHOLD_MS

    plugin_result = evaluate_rtt_with_forged_plugin(
        runs_dir=runs_dir,
        run_id=effective_run_id,
        rtt_ms=rtt_ms,
        probe_threshold_ms=threshold_to_use,
        error_count=int(normalized_health.get("samples_failed") or 0),
    )
    host_verdict = compute_host_verdict(
        health=normalized_health,
        telemetry=telemetry,
        plugin_result=plugin_result,
    )

    return {
        "version": str(raw_snapshot.get("version") or "0.3.1"),
        "mode": "snapshot_replay",
        "captured_at": str(raw_snapshot.get("captured_at") or ""),
        "replayed_at": _utc_now_iso(),
        "source_urls": raw_snapshot.get("source_urls", {}),
        "health": normalized_health,
        "telemetry": telemetry,
        "plugin": plugin_result,
        "host_verdict": host_verdict,
        "limitations": str(raw_snapshot.get("limitations") or LIMITATIONS_NOTE),
    }
