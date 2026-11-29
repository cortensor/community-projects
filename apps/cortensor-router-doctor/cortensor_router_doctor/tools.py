"""OpenMinion @tool definitions with explicit read-only vs write permission boundaries."""

from __future__ import annotations

import json
import os
import re
import statistics
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from openminion import tool


def _safe_resolve(raw_path: str, allowed_root: Path | None = None) -> Path:
    path = Path(raw_path).expanduser().resolve()
    if allowed_root is not None:
        root = allowed_root.resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Path {path} escapes allowed root {root}") from exc
    return path


def audit_config_data(data: dict[str, Any]) -> dict[str, Any]:
    """Pure deterministic auditor for OpenMinion agents.json (especially Cortensor provider config)."""
    findings: list[dict[str, str]] = []
    providers = data.get("providers", {}) if isinstance(data.get("providers"), dict) else {}
    agents = data.get("agents", {}) if isinstance(data.get("agents"), dict) else {}

    # 1. Check for inline API secrets across all providers
    for provider_name, cfg in providers.items():
        if not isinstance(cfg, dict):
            continue
        inline_key = str(cfg.get("api_key") or "").strip()
        if inline_key:
            findings.append(
                {
                    "code": "INLINE_PROVIDER_SECRET",
                    "severity": "critical",
                    "component": f"providers.{provider_name}",
                    "summary": (
                        f"Inline api_key detected in providers.{provider_name}; "
                        f"use env var {cfg.get('api_key_env') or 'PROVIDER_API_KEY'} instead."
                    ),
                    "recommendation": (
                        f"Clear providers.{provider_name}.api_key in agents.json and export "
                        f"{cfg.get('api_key_env') or 'API_KEY'} in your environment."
                    ),
                }
            )

    # 2. Deep audit of Cortensor Router provider settings
    cortensor = providers.get("cortensor")
    if isinstance(cortensor, dict):
        base_url = str(cortensor.get("base_url") or "")
        timeout_s = float(cortensor.get("timeout_seconds") or 0)
        precommit_s = float(cortensor.get("precommit_timeout_seconds") or 0)
        buffer_s = float(cortensor.get("transport_timeout_buffer_seconds") or 0)
        wait_attempts = int(cortensor.get("result_wait_attempts") or 0)
        pool = str(cortensor.get("session_pool") or "auto")
        dedicated = cortensor.get("dedicated_session_ids") or []
        ephemeral = cortensor.get("ephemeral_session_ids") or []

        if base_url and "/api/v2/completions" not in base_url and "/v1" not in base_url:
            findings.append(
                {
                    "code": "CORTENSOR_BASE_URL_PATH",
                    "severity": "high",
                    "component": "providers.cortensor",
                    "summary": f"Cortensor base_url ({base_url}) lacks /api/v2/completions or /v1 path.",
                    "recommendation": "Set providers.cortensor.base_url to http://127.0.0.1:8080/api/v2/completions (Router) or https://api.cortensor.app/v1 (Portal).",
                }
            )

        if precommit_s > 0 and timeout_s > 0 and timeout_s < (precommit_s + buffer_s):
            findings.append(
                {
                    "code": "CORTENSOR_TIMEOUT_UNDER_PRECOMMIT",
                    "severity": "high",
                    "component": "providers.cortensor",
                    "summary": (
                        f"timeout_seconds ({timeout_s}s) is smaller than precommit_timeout_seconds "
                        f"({precommit_s}s) + transport_timeout_buffer_seconds ({buffer_s}s)."
                    ),
                    "recommendation": f"Raise providers.cortensor.timeout_seconds to at least {int(precommit_s + buffer_s + 30)}s.",
                }
            )

        if wait_attempts < 2:
            findings.append(
                {
                    "code": "CORTENSOR_LOW_WAIT_ATTEMPTS",
                    "severity": "medium",
                    "component": "providers.cortensor",
                    "summary": f"result_wait_attempts is {wait_attempts}; decentralized miner consensus may fail transiently.",
                    "recommendation": "Set result_wait_attempts to 3 or higher with result_wait_interval_seconds >= 2.0.",
                }
            )

        if pool == "dedicated" and not dedicated:
            findings.append(
                {
                    "code": "CORTENSOR_EMPTY_DEDICATED_POOL",
                    "severity": "high",
                    "component": "providers.cortensor",
                    "summary": "session_pool is 'dedicated' but dedicated_session_ids is empty.",
                    "recommendation": "Populate dedicated_session_ids or switch session_pool to 'auto'.",
                }
            )
        if pool == "ephemeral" and not ephemeral:
            findings.append(
                {
                    "code": "CORTENSOR_EMPTY_EPHEMERAL_POOL",
                    "severity": "medium",
                    "component": "providers.cortensor",
                    "summary": "session_pool is 'ephemeral' but ephemeral_session_ids is empty.",
                    "recommendation": "Populate ephemeral_session_ids or switch session_pool to 'auto'.",
                }
            )

    # 3. Check per-agent profiles for documented OpenMinion 0.1.x pitfalls
    for agent_id, acfg in agents.items():
        if not isinstance(acfg, dict):
            continue
        if "permission_mode" in acfg:
            findings.append(
                {
                    "code": "UNSUPPORTED_AGENT_PERMISSION_MODE",
                    "severity": "medium",
                    "component": f"agents.{agent_id}",
                    "summary": f"agents.{agent_id} sets 'permission_mode', which is unsupported in OpenMinion 0.1.x agents.<id>.",
                    "recommendation": "Remove permission_mode from agents.<id> and use action_policy or runtime request permission_mode.",
                }
            )

    # 4. Gateway vs provider timeout mismatch
    gateway = data.get("gateway", {}) if isinstance(data.get("gateway"), dict) else {}
    gw_timeout = float(gateway.get("api_turn_timeout_seconds") or 0)
    default_agent = str(data.get("default_agent") or "")
    default_provider = ""
    if default_agent and isinstance(agents.get(default_agent), dict):
        default_provider = str(agents[default_agent].get("provider") or "")
    if default_provider == "cortensor" and 0 < gw_timeout < 120:
        findings.append(
            {
                "code": "GATEWAY_TIMEOUT_TOO_SHORT_FOR_CORTENSOR",
                "severity": "medium",
                "component": "gateway",
                "summary": f"gateway.api_turn_timeout_seconds ({gw_timeout}s) is short for decentralized Cortensor router turns.",
                "recommendation": "Increase gateway.api_turn_timeout_seconds to 180-420s when routing through Cortensor.",
            }
        )

    return {
        "default_agent": default_agent,
        "default_provider": default_provider,
        "providers_configured": sorted(providers.keys()),
        "finding_count": len(findings),
        "findings": findings,
    }


def parse_router_log_text(text: str) -> dict[str, Any]:
    """Parse Cortensor Router / OpenMinion log lines into structured incident metrics."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    counts: dict[str, int] = {
        "precommit_timeout": 0,
        "session_pool_exhausted": 0,
        "http_5xx": 0,
        "auth_error": 0,
        "rate_limited": 0,
        "tool_policy_denied": 0,
        "ok_completions": 0,
    }
    latencies_ms: list[float] = []
    samples: list[str] = []

    lat_re = re.compile(r"latency[=_:\s]+(\d+(?:\.\d+)?)\s*ms", re.IGNORECASE)
    for ln in lines:
        low = ln.lower()
        m = lat_re.search(ln)
        if m:
            latencies_ms.append(float(m.group(1)))

        if "precommit" in low and ("timeout" in low or "timed out" in low):
            counts["precommit_timeout"] += 1
            if len(samples) < 5:
                samples.append(ln[:160])
        elif "session" in low and ("exhausted" in low or "no available session" in low):
            counts["session_pool_exhausted"] += 1
            if len(samples) < 5:
                samples.append(ln[:160])
        elif any(code in low for code in (" 502 ", " 503 ", " 504 ", "status=502", "status=503", "status=504")):
            counts["http_5xx"] += 1
            if len(samples) < 5:
                samples.append(ln[:160])
        elif any(tok in low for tok in ("401", "403", "invalid api key", "unauthorized")):
            counts["auth_error"] += 1
            if len(samples) < 5:
                samples.append(ln[:160])
        elif "429" in low or "rate limit" in low:
            counts["rate_limited"] += 1
            if len(samples) < 5:
                samples.append(ln[:160])
        elif "confirmation denied" in low or "policy_denied" in low:
            counts["tool_policy_denied"] += 1
        elif "completion_ok" in low or "status=200" in low:
            counts["ok_completions"] += 1

    p50 = round(statistics.median(latencies_ms), 1) if latencies_ms else None
    p95 = (
        round(sorted(latencies_ms)[min(len(latencies_ms) - 1, int(0.95 * len(latencies_ms)))], 1)
        if latencies_ms
        else None
    )
    total_errors = sum(
        counts[k]
        for k in ("precommit_timeout", "session_pool_exhausted", "http_5xx", "auth_error", "rate_limited")
    )
    return {
        "total_lines": len(lines),
        "total_errors": total_errors,
        "counts": counts,
        "latency_ms": {"count": len(latencies_ms), "p50": p50, "p95": p95},
        "error_samples": samples,
    }


@tool(min_scope="READ_ONLY", idempotent=True)
def audit_openminion_config(config_path: str) -> str:
    """Audit an OpenMinion agents.json file for Cortensor Router, secret-leak, and timeout issues."""
    path = _safe_resolve(config_path)
    if not path.exists():
        return json.dumps({"error": f"Config not found: {path}"})
    data = json.loads(path.read_text(encoding="utf-8"))
    report = audit_config_data(data)
    report["config_path"] = str(path)
    return json.dumps(report, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def probe_inference_endpoint(base_url: str = "http://127.0.0.1:11434") -> str:
    """Probe a local Ollama, OpenAI-compatible, or Cortensor Router endpoint for reachability and latency."""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("http", "https"):
        return json.dumps({"error": f"Unsupported scheme in {base_url!r}"})

    clean = base_url.rstrip("/")
    candidates = [f"{clean}/api/tags", f"{clean}/models", f"{clean}/health"]
    if clean.endswith("/api/v2/completions"):
        root = clean[: -len("/api/v2/completions")]
        candidates = [f"{root}/api/v2/status", f"{root}/health", clean]

    t0 = time.perf_counter()
    for target in candidates:
        try:
            resp = httpx.get(target, timeout=5.0)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            models: list[str] = []
            if resp.status_code == 200:
                try:
                    payload = resp.json()
                    if isinstance(payload, dict) and isinstance(payload.get("models"), list):
                        models = [str(m.get("name") or m.get("id") or "") for m in payload["models"][:8]]
                    elif isinstance(payload, dict) and isinstance(payload.get("data"), list):
                        models = [str(m.get("id") or "") for m in payload["data"][:8]]
                except Exception:
                    pass
            return json.dumps(
                {
                    "reachable": resp.status_code < 500,
                    "probe_url": target,
                    "http_status": resp.status_code,
                    "latency_ms": elapsed_ms,
                    "models_detected": [m for m in models if m],
                },
                indent=2,
            )
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
    return json.dumps(
        {
            "reachable": False,
            "base_url": base_url,
            "error": last_err,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
        indent=2,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def parse_router_logs(log_path: str) -> str:
    """Parse a Cortensor Router or OpenMinion log file and summarize errors and latency percentiles."""
    path = _safe_resolve(log_path)
    if not path.exists():
        return json.dumps({"error": f"Log file not found: {path}"})
    summary = parse_router_log_text(path.read_text(encoding="utf-8", errors="replace"))
    summary["log_path"] = str(path)
    return json.dumps(summary, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_runtime_environment(workspace_dir: str = ".") -> str:
    """Check OS, Python, OpenMinion env roots, and Windows NTFS permission-check caveats."""
    root = _safe_resolve(workspace_dir)
    is_windows = os.name == "nt"
    data_root = os.environ.get("OPENMINION_DATA_ROOT") or str(root / ".openminion")
    return json.dumps(
        {
            "os": os.name,
            "platform_caveat": (
                "Windows NTFS reports 0o777 in os.stat().st_mode; OpenMinion doctor emits false-positive chmod warnings."
                if is_windows
                else "POSIX file modes accurately enforced."
            ),
            "workspace_dir": str(root),
            "openminion_home": os.environ.get("OPENMINION_HOME") or "(unset)",
            "openminion_data_root": data_root,
            "cortensor_api_key_set": bool(os.environ.get("CORTENSOR_API_KEY")),
        },
        indent=2,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def collect_node_snapshot(config_path: str, log_path: str, base_url: str = "http://127.0.0.1:11434") -> str:
    """Run all read-only Cortensor/OpenMinion diagnostics (config, router logs, endpoint probe, OS env) in one call."""
    return json.dumps(
        {
            "config_audit": json.loads(audit_openminion_config(config_path)),
            "router_logs": json.loads(parse_router_logs(log_path)),
            "endpoint_probe": json.loads(probe_inference_endpoint(base_url)),
            "runtime_env": json.loads(inspect_runtime_environment(str(Path(config_path).resolve().parent.parent))),
        },
        indent=2,
    )


@tool(tags=("remediation", "write"))
def write_remediation_runbook(output_path: str, markdown_body: str) -> str:
    """Write a markdown incident remediation runbook to disk. Requires OpenMinion action-policy approval."""
    target = _safe_resolve(output_path, allowed_root=Path.cwd())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown_body.strip() + "\n", encoding="utf-8")
    return json.dumps(
        {
            "written": True,
            "path": str(target),
            "bytes": target.stat().st_size,
        },
        indent=2,
    )
