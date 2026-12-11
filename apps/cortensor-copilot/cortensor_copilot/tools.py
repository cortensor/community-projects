"""Typed OpenMinion @tool definitions for Cortensor builder diagnostics."""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from openminion import tool


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_cortensor_config(config_path: str) -> str:
    """Audit an OpenMinion agents.json file for Cortensor Router/Portal misconfigurations and 0.1.25 SDK traps."""
    p = Path(config_path)
    if not p.exists():
        return json.dumps({"ok": False, "error": f"Config not found: {config_path}"})

    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"Invalid JSON: {exc}"})

    findings: list[dict[str, str]] = []
    gateway_timeout = int((raw.get("gateway") or {}).get("api_turn_timeout_seconds", 45))
    providers = raw.get("providers") or {}
    agents = raw.get("agents") or {}

    def check_provider_block(label: str, provider_name: str, cfg: dict[str, Any]) -> None:
        base_url = str(cfg.get("base_url") or "").strip()
        api_mode = str(cfg.get("api_mode") or "auto").strip().lower()
        timeout_s = int(cfg.get("timeout_seconds") or 0)
        api_key = str(cfg.get("api_key") or "").strip()
        parsed_path = urlparse(base_url).path if base_url else ""

        if api_key and not api_key.startswith("${") and len(api_key) >= 12 and api_key.lower() not in {"demo-local-key", "test-key"}:
            findings.append({
                "id": "SEC-PLAIN-KEY",
                "severity": "critical",
                "category": "security",
                "summary": f"{label}: plaintext api_key stored in config instead of api_key_env",
                "evidence": f"{label}.api_key has length {len(api_key)}",
                "recommended_fix": "Move secret to CORTENSOR_API_KEY env var and set api_key='' with api_key_env='CORTENSOR_API_KEY'.",
            })

        if provider_name == "cortensor":
            if parsed_path.lower().endswith("/chat/completions"):
                findings.append({
                    "id": "CORTENSOR-URL-001",
                    "severity": "critical",
                    "category": "sdk_compat",
                    "summary": f"{label}: '/chat/completions' triggers OpenMinion 0.1.25 double-/chat URL bug and mode misclassification",
                    "evidence": f"base_url='{base_url}' with api_mode='{api_mode}'",
                    "recommended_fix": "Use base URL ending in '/v1' (without '/chat/completions') and set api_mode='openai_chat', or apply PR #1 fix.",
                })
            if parsed_path.endswith("/completions/"):
                findings.append({
                    "id": "CORTENSOR-URL-002",
                    "severity": "high",
                    "category": "sdk_compat",
                    "summary": f"{label}: trailing slash on '/completions/' causes api_mode='auto' misclassification in 0.1.25",
                    "evidence": f"base_url='{base_url}'",
                    "recommended_fix": "Strip trailing slash so URL ends cleanly in '/api/v2/completions'.",
                })
            sess = cfg.get("session_id")
            sess_ids = cfg.get("session_ids") or cfg.get("dedicated_session_ids") or cfg.get("ephemeral_session_ids")
            if api_mode in ("auto", "cortensor_completion") and "/completions" in parsed_path and not parsed_path.endswith("/chat/completions"):
                if sess is None and not sess_ids:
                    findings.append({
                        "id": "CORTENSOR-SESS-001",
                        "severity": "high",
                        "category": "config",
                        "summary": f"{label}: Cortensor completion mode has no session_id or session_ids configured",
                        "evidence": "session_id=None, session_ids=[]",
                        "recommended_fix": "Configure session_id or dedicated_session_ids/ephemeral_session_ids for router pool failover.",
                    })
            if int(cfg.get("empty_result_max_attempts", 3)) <= 0:
                findings.append({
                    "id": "CORTENSOR-RETRY-001",
                    "severity": "high",
                    "category": "sdk_compat",
                    "summary": f"{label}: empty_result_max_attempts <= 0 triggers raw AssertionError in OpenMinion 0.1.25",
                    "evidence": f"empty_result_max_attempts={cfg.get('empty_result_max_attempts')}",
                    "recommended_fix": "Set empty_result_max_attempts >= 1 (recommended: 3).",
                })

        is_portal = (
            "api.cortensor.app" in base_url.lower()
            or (cfg.get("provider_identity") or {}).get("service_vendor") == "cortensor"
        )
        if provider_name == "openai" and is_portal and timeout_s > gateway_timeout:
            findings.append({
                "id": "CORTENSOR-TIMEOUT-001",
                "severity": "critical",
                "category": "sdk_compat",
                "summary": f"{label}: Cortensor Portal timeout ({timeout_s}s) is silently clamped to gateway.api_turn_timeout_seconds ({gateway_timeout}s) in 0.1.25",
                "evidence": f"provider timeout_seconds={timeout_s}, gateway.api_turn_timeout_seconds={gateway_timeout}",
                "recommended_fix": f"Raise gateway.api_turn_timeout_seconds to {timeout_s + 5} (or pass timeout_seconds={timeout_s} to Agent.run), and apply PR #1 timeout.py fix.",
            })

    for pname, pcfg in providers.items():
        if isinstance(pcfg, dict):
            check_provider_block(f"providers.{pname}", pname, pcfg)
    for aid, acfg in agents.items():
        if isinstance(acfg, dict) and isinstance(acfg.get("provider_config_overrides"), dict):
            check_provider_block(
                f"agents.{aid}.provider_config_overrides",
                str(acfg.get("provider") or ""),
                acfg["provider_config_overrides"],
            )

    return json.dumps({
        "ok": True,
        "config_path": str(p),
        "gateway_api_turn_timeout_seconds": gateway_timeout,
        "agents_found": sorted(agents.keys()),
        "finding_count": len(findings),
        "findings": findings,
    }, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def probe_cortensor_endpoint(base_url: str, mode: str = "auto", timeout_seconds: float = 5.0) -> str:
    """Run a bounded read-only HTTP readiness probe against a Cortensor Router or Portal endpoint."""
    url = base_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return json.dumps({"ok": False, "reachable": False, "error": f"Unsupported scheme: {parsed.scheme}"})

    # Construct non-destructive health/models URL
    if url.lower().endswith("/api/v2/completions"):
        probe_url = f"{parsed.scheme}://{parsed.netloc}/api/v1/status"
    elif url.lower().endswith("/chat/completions"):
        probe_url = url[: -len("/chat/completions")] + "/models"
    elif url.lower().endswith("/v1"):
        probe_url = f"{url}/models"
    else:
        probe_url = f"{url}/v1/models"

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=min(max(timeout_seconds, 1.0), 15.0)) as client:
            resp = client.get(probe_url, headers={"Accept": "application/json"})
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        body_preview = resp.text[:400]
        parsed_body = None
        try:
            parsed_body = resp.json()
        except Exception:
            pass
        return json.dumps({
            "ok": True,
            "reachable": True,
            "probed_url": probe_url,
            "mode_requested": mode,
            "http_status": resp.status_code,
            "latency_ms": latency_ms,
            "auth_required": resp.status_code in (401, 403),
            "json_keys": sorted(parsed_body.keys()) if isinstance(parsed_body, dict) else [],
            "body_preview": body_preview,
        }, indent=2)
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return json.dumps({
            "ok": False,
            "reachable": False,
            "probed_url": probe_url,
            "latency_ms": latency_ms,
            "error": f"{type(exc).__name__}: {exc}",
        }, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def analyze_router_logs(log_path: str, limit: int = 100) -> str:
    """Parse Cortensor router or OpenMinion runtime logs for URN delays, precommit timeouts, empty payloads, and 404 URL errors."""
    p = Path(log_path)
    if not p.exists():
        return json.dumps({"ok": False, "error": f"Log file not found: {log_path}"})

    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, min(limit, 500)):]
    patterns = {
        "double_chat_url_404": re.compile(r"/chat/chat/completions|404.*chat/completions", re.I),
        "turn_timeout_45s": re.compile(r"TurnTimeoutError|timeout.*45(\.0)?s|exceeded\s+45s", re.I),
        "precommit_timeout": re.compile(r"precommit.*timeout|timed out waiting for precommit", re.I),
        "urn_pending_or_empty": re.compile(r"EMPTY_PAYLOAD|urn:.*pending|empty result after", re.I),
        "session_pool_exhausted": re.compile(r"no available session|session_id.*missing|session pool", re.I),
    }
    counts: dict[str, int] = {k: 0 for k in patterns}
    samples: dict[str, list[str]] = {k: [] for k in patterns}
    for line in lines:
        for key, rx in patterns.items():
            if rx.search(line):
                counts[key] += 1
                if len(samples[key]) < 3:
                    samples[key].append(line[:220])

    return json.dumps({
        "ok": True,
        "log_path": str(p),
        "lines_scanned": len(lines),
        "incident_counts": counts,
        "evidence_samples": {k: v for k, v in samples.items() if v},
    }, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def query_incident_memory(bundle_path: str, topic: str = "cortensor") -> str:
    """Search a saved OpenMinion MemoryBundle JSON file for past Cortensor incident resolutions."""
    p = Path(bundle_path)
    if not p.exists():
        return json.dumps({"ok": True, "matches": [], "note": "No existing incident MemoryBundle found."})
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"Unable to parse bundle: {exc}"})

    records = raw.get("records") or raw.get("items") or []
    needle = topic.lower().strip()
    matches = []
    for rec in records:
        blob = json.dumps(rec).lower()
        if not needle or any(tok in blob for tok in needle.split()):
            matches.append({
                "id": rec.get("id") or rec.get("record_id"),
                "summary": rec.get("content") or rec.get("text") or rec.get("summary"),
                "tags": rec.get("tags") or [],
            })
    return json.dumps({"ok": True, "bundle_path": str(p), "match_count": len(matches), "matches": matches[:10]}, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def run_full_readiness_diagnostics(
    config_path: str,
    router_endpoint_url: str,
    log_path: str,
    bundle_path: str,
) -> str:
    """Run all four read-only Cortensor diagnostics (config, endpoint probe, router logs, incident memory) in one low-roundtrip call."""
    cfg = json.loads(inspect_cortensor_config(config_path))
    probe = json.loads(probe_cortensor_endpoint(router_endpoint_url))
    logs = json.loads(analyze_router_logs(log_path, limit=100))
    mem = json.loads(query_incident_memory(bundle_path, topic="cortensor"))
    return json.dumps({
        "config_findings": cfg.get("findings", []),
        "finding_count": cfg.get("finding_count", 0),
        "endpoint_reachable": probe.get("reachable", False),
        "endpoint_http_status": probe.get("http_status"),
        "log_incidents": {k: v for k, v in (logs.get("incident_counts") or {}).items() if v > 0},
        "memory_matches": [m.get("summary") for m in (mem.get("matches") or [])[:3]],
    }, separators=(",", ":"))


@tool(min_scope="WRITE_SAFE", idempotent=False)
def apply_config_remediation(config_path: str, patch_json: str, backup: bool = True) -> str:
    """Apply a validated safe JSON remediation patch to an OpenMinion agents.json file (policy-gated WRITE_SAFE)."""
    p = Path(config_path)
    if not p.exists():
        return json.dumps({"ok": False, "error": f"Config not found: {config_path}"})

    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
        patch = json.loads(patch_json)
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"Invalid JSON input: {exc}"})

    backup_path = None
    if backup:
        backup_path = str(p.with_suffix(p.suffix + ".bak"))
        shutil.copy2(p, backup_path)

    applied: list[str] = []
    # Safe deep merge restricted to known non-secret operational keys
    ALLOWED_SECTIONS = {"gateway", "providers", "agents"}
    for key, val in patch.items():
        if key not in ALLOWED_SECTIONS:
            continue
        if isinstance(val, dict) and isinstance(cfg.get(key), dict):
            _deep_merge_safe(cfg[key], val, prefix=key, applied=applied)
        else:
            cfg[key] = val
            applied.append(key)

    p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return json.dumps({
        "ok": True,
        "config_path": str(p),
        "backup_path": backup_path,
        "applied_paths": applied,
    }, indent=2)


def _deep_merge_safe(dst: dict[str, Any], src: dict[str, Any], *, prefix: str, applied: list[str]) -> None:
    for k, v in src.items():
        if k == "api_key" and isinstance(v, str) and len(v) > 0:
            # Never allow automated patch to write raw secrets into config
            continue
        full = f"{prefix}.{k}"
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge_safe(dst[k], v, prefix=full, applied=applied)
        else:
            dst[k] = v
            applied.append(full)
