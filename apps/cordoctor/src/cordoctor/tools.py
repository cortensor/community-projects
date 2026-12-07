"""OpenMinion @tool definitions for CorDoctor (Read-Only Diagnostics vs Write-Gated Remediation)."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from openminion import tool

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}|cor_[A-Za-z0-9_\-]{8,})"
)

KNOWN_FIX_CODES = frozenset(
    {
        "fix_cortensor_session",
        "fix_cortensor_timeouts",
        "fix_portable_storage_path",
        "scrub_plaintext_api_key",
        "restore_console_channel",
        "fix_gateway_timeout",
        "ensure_gitignore_env",
        "quarantine_drifting_router",
    }
)


def canonical_sha256_digest(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest over canonical JSON."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _pairwise_token_cosine(texts: list[str]) -> float:
    """Compute mean pairwise cosine similarity over normalized token counts."""
    if len(texts) < 2:
        return 1.0 if len(texts) == 1 and texts[0].strip() else 0.0
    vectors = [Counter(re.findall(r"[a-z0-9_]+", t.lower())) for t in texts]
    scores: list[float] = []
    for i in range(len(vectors)):
        for j in range(i + 1, len(vectors)):
            a, b = vectors[i], vectors[j]
            if not a or not b:
                scores.append(0.0)
                continue
            dot = sum(a[k] * b[k] for k in a.keys() & b.keys())
            norm_a = math.sqrt(sum(v * v for v in a.values()))
            norm_b = math.sqrt(sum(v * v for v in b.values()))
            scores.append(dot / (norm_a * norm_b) if norm_a and norm_b else 0.0)
    return round(sum(scores) / len(scores), 4) if scores else 0.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def redact_secrets(text: str) -> str:
    """Redact API keys and bearer tokens before returning evidence to any model or log."""
    return _SECRET_PATTERN.sub("[REDACTED_SECRET]", text)


def _parse_dotenv_keys(dotenv_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not dotenv_path.is_file():
        return values
    for raw_line in dotenv_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        val = val.strip().strip("'").strip('"')
        if key:
            values[key] = val
    return values


def _locate_agents_json(workspace: Path) -> Path | None:
    for candidate in (workspace / "agents.json", workspace / ".openminion" / "agents.json"):
        if candidate.is_file():
            return candidate
    return None


def analyze_workspace_config(workspace_dir: str) -> dict[str, Any]:
    """Deterministic static + runtime-rule analyzer shared by read-only tools and tests."""
    workspace = Path(workspace_dir).expanduser().resolve()
    cfg_path = _locate_agents_json(workspace)
    if cfg_path is None:
        return {
            "status": "error",
            "workspace": str(workspace),
            "error": "No agents.json found in workspace root or .openminion/agents.json",
            "detected_issues": [],
        }

    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {
            "status": "error",
            "config_path": str(cfg_path),
            "error": f"Malformed JSON in agents.json: {exc}",
            "detected_issues": [],
        }

    dotenv_vars = _parse_dotenv_keys(workspace / ".env")
    issues: list[dict[str, str]] = []

    # 1. Storage path checks (including OpenMinion 0.1.22 empty-string SQLite crash)
    storage = cfg.get("storage") or {}
    if storage.get("backend", "sqlite") == "sqlite" and "path" in storage:
        raw_storage_path = str(storage.get("path") or "")
        if not raw_storage_path.strip():
            issues.append(
                {
                    "code": "STORAGE_EMPTY_PATH_BUG",
                    "severity": "critical",
                    "component": "storage.path",
                    "evidence": 'storage.path is "" (empty string)',
                    "remediation_code": "fix_portable_storage_path",
                    "detail": (
                        "Empty storage.path='' crashed OpenMinion <=0.1.22 via Path('') -> '.' "
                        "(fixed upstream in OpenMinion 0.1.23 via PR #771). Set explicit relative "
                        "'state/openminion.db' for cross-version config portability."
                    ),
                }
            )
        else:
            sp = Path(raw_storage_path)
            if sp.is_absolute() and not str(sp).startswith(str(workspace)):
                issues.append(
                    {
                        "code": "NON_PORTABLE_STORAGE_PATH",
                        "severity": "high",
                        "component": "storage.path",
                        "evidence": f"Hardcoded foreign absolute path: {raw_storage_path}",
                        "remediation_code": "fix_portable_storage_path",
                        "detail": (
                            "`openminion setup` bakes an absolute machine path into storage.path, "
                            "breaking reproducibility across developer machines."
                        ),
                    }
                )

    # 2. Plaintext API keys in agents.json
    providers = cfg.get("providers") or {}
    for prov_name, prov_cfg in providers.items():
        if isinstance(prov_cfg, dict) and str(prov_cfg.get("api_key") or "").strip():
            key_len = len(str(prov_cfg["api_key"]).strip())
            issues.append(
                {
                    "code": "PLAINTEXT_API_KEY_IN_CONFIG",
                    "severity": "critical",
                    "component": f"providers.{prov_name}.api_key",
                    "evidence": f"Plaintext api_key (len={key_len}) committed in agents.json",
                    "remediation_code": "scrub_plaintext_api_key",
                    "detail": "Credentials must use api_key_env and environment variables, never plaintext JSON.",
                }
            )

    agents_map = cfg.get("agents") or {}
    for agent_id, agent_cfg in agents_map.items():
        if not isinstance(agent_cfg, dict):
            continue
        pco = agent_cfg.get("provider_config_overrides") or {}
        if str(pco.get("api_key") or "").strip():
            issues.append(
                {
                    "code": "PLAINTEXT_API_KEY_IN_CONFIG",
                    "severity": "critical",
                    "component": f"agents.{agent_id}.provider_config_overrides.api_key",
                    "evidence": f"Plaintext api_key found in agent '{agent_id}' overrides",
                    "remediation_code": "scrub_plaintext_api_key",
                    "detail": "Move credential to .env and reference via api_key_env.",
                }
            )
        for conn_id, conn in (agent_cfg.get("model_connections") or {}).items():
            conn_pco = (conn or {}).get("provider_config_overrides") or {}
            if str(conn_pco.get("api_key") or "").strip():
                issues.append(
                    {
                        "code": "PLAINTEXT_API_KEY_IN_CONFIG",
                        "severity": "critical",
                        "component": f"agents.{agent_id}.model_connections.{conn_id}.api_key",
                        "evidence": f"Plaintext api_key found in model_connection '{conn_id}'",
                        "remediation_code": "scrub_plaintext_api_key",
                        "detail": "Move credential to .env and reference via api_key_env.",
                    }
                )

    # 3. Cortensor provider configuration & session/timeout checks
    default_agent_id = str(cfg.get("default_agent") or "")
    default_agent = agents_map.get(default_agent_id) or {}
    uses_cortensor = (
        default_agent.get("provider") == "cortensor"
        or any(
            isinstance(a, dict) and a.get("provider") == "cortensor"
            for a in agents_map.values()
        )
    )
    cortensor_cfg = providers.get("cortensor") or {}
    if uses_cortensor and isinstance(cortensor_cfg, dict):
        api_mode = str(cortensor_cfg.get("api_mode") or "auto").strip().lower()
        base_url = str(cortensor_cfg.get("base_url") or "").strip()
        is_completion = (
            api_mode == "cortensor_completion"
            or (api_mode not in {"openai_chat"} and base_url.lower().endswith("/completions"))
        )
        if is_completion:
            candidates = [
                cortensor_cfg.get("session_id"),
                *(cortensor_cfg.get("session_ids") or []),
                *(cortensor_cfg.get("dedicated_session_ids") or []),
                *(cortensor_cfg.get("ephemeral_session_ids") or []),
            ]
            valid_sessions = [
                int(x)
                for x in candidates
                if isinstance(x, (int, str)) and str(x).isdigit() and int(x) > 0
            ]
            env_session = dotenv_vars.get("CORTENSOR_SESSION_ID") or os.environ.get(
                "CORTENSOR_SESSION_ID", ""
            )
            if not valid_sessions:
                env_note = (
                    f" (Note: CORTENSOR_SESSION_ID={env_session} is in env, which openminion "
                    "doctor's probe_provider_session still ignores in 0.1.25 unless set in agents.json!)"
                    if env_session
                    else ""
                )
                issues.append(
                    {
                        "code": "CORTENSOR_SESSION_MISSING",
                        "severity": "critical",
                        "component": "providers.cortensor.session_id",
                        "evidence": f"Completion mode active ({base_url}) with no positive session_id{env_note}",
                        "remediation_code": "fix_cortensor_session",
                        "detail": (
                            "Cortensor Router completion transport (/api/v2/completions) requires "
                            "at least one positive pre-created session ID."
                        ),
                    }
                )

        timeout_s = int(cortensor_cfg.get("timeout_seconds") or 0)
        precommit_s = int(cortensor_cfg.get("precommit_timeout_seconds") or 300)
        if timeout_s < precommit_s + 60:
            issues.append(
                {
                    "code": "CORTENSOR_TIMEOUT_HEADROOM_LOW",
                    "severity": "high",
                    "component": "providers.cortensor.timeout_seconds",
                    "evidence": (
                        f"timeout_seconds={timeout_s}s < precommit_timeout_seconds ({precommit_s}s) "
                        "+ 60s minimum headroom"
                    ),
                    "remediation_code": "fix_cortensor_timeouts",
                    "detail": (
                        "CortensorProvider requires >=60s headroom above precommit_timeout_seconds "
                        "to allow off-chain miner result polling and validation."
                    ),
                }
            )

    # 4. Channels & Gateway timeout checks
    enabled_channels = list(cfg.get("enabled_channels") or [])
    default_channel = str(default_agent.get("default_channel") or "console")
    if not enabled_channels or default_channel not in enabled_channels:
        issues.append(
            {
                "code": "CHANNEL_ROUTING_MISMATCH",
                "severity": "high" if not enabled_channels else "medium",
                "component": "enabled_channels",
                "evidence": f"enabled_channels={enabled_channels}, default_channel={default_channel!r}",
                "remediation_code": "restore_console_channel",
                "detail": "Default channel must be listed in enabled_channels for turn delivery.",
            }
        )

    gateway = cfg.get("gateway") or {}
    gw_timeout = int(gateway.get("api_turn_timeout_seconds") or 45)
    if gw_timeout < 30:
        issues.append(
            {
                "code": "GATEWAY_TURN_TIMEOUT_TOO_LOW",
                "severity": "high",
                "component": "gateway.api_turn_timeout_seconds",
                "evidence": f"api_turn_timeout_seconds={gw_timeout}s (< 30s)",
                "remediation_code": "fix_gateway_timeout",
                "detail": (
                    "OpenMinion 0.1.22 executes multi-call turns (fact extraction + planner + "
                    "tool call + closure judge); timeouts < 30s cause premature TurnTimeoutError."
                ),
            }
        )

    return {
        "status": "ok",
        "config_path": str(cfg_path),
        "default_agent": default_agent_id,
        "uses_cortensor": uses_cortensor,
        "issue_count": len(issues),
        "detected_issues": issues,
    }


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_openminion_config(workspace_dir: str) -> str:
    """Inspect OpenMinion agents.json in workspace_dir for Cortensor, storage, channel, timeout, and secret issues."""
    return json.dumps(analyze_workspace_config(workspace_dir), indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_env_and_gitignore(workspace_dir: str) -> str:
    """Audit .env credential presence (redacted) and .gitignore secret-protection posture in workspace_dir."""
    workspace = Path(workspace_dir).expanduser().resolve()
    dotenv_path = workspace / ".env"
    gitignore_path = workspace / ".gitignore"

    dotenv_vars = _parse_dotenv_keys(dotenv_path)
    gitignore_lines = (
        [
            ln.strip()
            for ln in gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        if gitignore_path.is_file()
        else []
    )
    dotenv_ignored = any(
        pat in {".env", ".env*", "*.env", "/.env"} for pat in gitignore_lines
    )

    tracked_env_summary = {
        key: f"present(len={len(val)})" if val else "empty"
        for key, val in sorted(dotenv_vars.items())
    }
    issues: list[dict[str, str]] = []
    if dotenv_path.is_file() and not dotenv_ignored:
        issues.append(
            {
                "code": "UNIGNORED_DOTENV_RISK",
                "severity": "critical",
                "component": ".gitignore",
                "evidence": ".env exists in workspace but is NOT covered by .gitignore",
                "remediation_code": "ensure_gitignore_env",
            }
        )

    return json.dumps(
        {
            "workspace": str(workspace),
            "dotenv_exists": dotenv_path.is_file(),
            "gitignore_exists": gitignore_path.is_file(),
            "dotenv_ignored_by_git": dotenv_ignored,
            "dotenv_keys_redacted": tracked_env_summary,
            "detected_issues": issues,
        },
        indent=2,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def scan_runtime_logs(workspace_dir: str) -> str:
    """Scan runtime and Cortensor router logs in workspace_dir for error signatures with automatic secret redaction."""
    workspace = Path(workspace_dir).expanduser().resolve()
    log_files: list[Path] = []
    for search_dir in (workspace / "logs", workspace / ".openminion"):
        if search_dir.is_dir():
            log_files.extend(sorted(search_dir.rglob("*.log"))[:10])

    signatures = (
        ("EMPTY_URN_CONTENT", "Cortensor miner returned empty IPFS/URN payload"),
        ("provider.cortensor.session_id", "Cortensor completion session probe failed"),
        ("unable to open database file", "SQLite storage path resolution failure"),
        ("channels.enabled", "No enabled channels configured in runtime"),
        ("TurnTimeoutError", "Turn deadline exceeded before completion"),
        ("429", "Provider HTTP 429 rate-limit encountered"),
        ("QUEUE_FULL", "Turn input queue wedged (steer_current saturation)"),
        ("policy_confirmation_prompt", "Unapproved write @tool paused by action_policy"),
        ("AgentOutputValidationError", "Structured output validation failed"),
    )

    matches: list[dict[str, Any]] = []
    for log_file in log_files:
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        for line_no, raw_line in enumerate(lines[-250:], start=max(1, len(lines) - 249)):
            for token, meaning in signatures:
                if token in raw_line:
                    matches.append(
                        {
                            "file": str(log_file.relative_to(workspace)),
                            "line": line_no,
                            "signature": token,
                            "meaning": meaning,
                            "excerpt": redact_secrets(raw_line.strip())[:240],
                        }
                    )

    return json.dumps(
        {
            "scanned_log_files": [str(f.relative_to(workspace)) for f in log_files],
            "match_count": len(matches),
            "matches": matches[:25],
        },
        indent=2,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def probe_endpoint_health(endpoint_url: str) -> str:
    """Perform a safe, bounded read-only HTTP reachability check against an inference base URL."""
    parsed = urllib.parse.urlparse(endpoint_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return json.dumps({"ok": False, "error": "Invalid HTTP/HTTPS endpoint URL"})

    probe_target = endpoint_url.rstrip("/")
    if probe_target.endswith("/v1"):
        probe_target = f"{probe_target}/models"

    started = time.perf_counter()
    req = urllib.request.Request(
        probe_target,
        method="GET",
        headers={"User-Agent": "CorDoctor-HealthProbe/0.1", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            return json.dumps(
                {
                    "reachable": True,
                    "http_status": resp.status,
                    "latency_ms": latency_ms,
                    "probed_url": probe_target,
                }
            )
    except urllib.error.HTTPError as exc:
        # HTTP 401/403/405 proves the endpoint is reachable and speaking HTTP!
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return json.dumps(
            {
                "reachable": exc.code in {400, 401, 403, 404, 405},
                "http_status": exc.code,
                "latency_ms": latency_ms,
                "probed_url": probe_target,
                "note": f"HTTP {exc.code} response received (auth or method gate active)",
            }
        )
    except Exception as exc:  # noqa: BLE001
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return json.dumps(
            {
                "reachable": False,
                "latency_ms": latency_ms,
                "probed_url": probe_target,
                "error": redact_secrets(str(exc)),
            }
        )


def probe_cortensor_poi_sla_sync(
    endpoint_url: str,
    *,
    rounds: int = 3,
    api_mode: str = "auto",
    session_id: int = 7,
    model: str = "gpt-oss-20b",
    latency_sla_ms: float = 1500.0,
    poi_min_agreement: float = 0.75,
    timeout_seconds: float = 8.0,
) -> dict[str, Any]:
    """Run redundant Cortensor Router v2 / Portal probes to score PoI consensus & SLA latency."""
    parsed = urllib.parse.urlparse(endpoint_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {
            "ok": False,
            "poi_verdict": "UNREACHABLE",
            "error": "Invalid HTTP/HTTPS endpoint URL",
            "detected_issues": [
                {
                    "code": "CORTENSOR_ENDPOINT_UNREACHABLE",
                    "severity": "critical",
                    "component": "providers.cortensor.base_url",
                    "evidence": f"Invalid URL: {endpoint_url!r}",
                    "remediation_code": "manual",
                }
            ],
        }

    rounds = max(1, min(int(rounds), 6))
    clean_url = endpoint_url.strip().rstrip("/")
    mode = api_mode.strip().lower()
    if mode == "auto":
        mode = "cortensor_completion" if clean_url.endswith("/completions") else "openai_chat"

    if mode == "cortensor_completion":
        target_url = (
            clean_url
            if clean_url.endswith("/completions")
            else f"{clean_url}/api/v2/completions"
        )
    else:
        target_url = (
            clean_url
            if clean_url.endswith("/chat/completions")
            else (f"{clean_url}/chat/completions" if clean_url.endswith("/v1") else f"{clean_url}/v1/chat/completions")
        )

    probe_prompt = (
        "Cortensor PoI diagnostic health check: confirm quorum readiness in one deterministic sentence."
    )
    round_results: list[dict[str, Any]] = []
    latencies: list[float] = []
    texts: list[str] = []
    empty_urn_count = 0
    success_count = 0

    for round_idx in range(1, rounds + 1):
        if mode == "cortensor_completion":
            body_obj: dict[str, Any] = {
                "model": model,
                "session_id": int(session_id),
                "prompt": probe_prompt,
                "max_tokens": 64,
                "temperature": 0.0,
            }
        else:
            body_obj = {
                "model": model,
                "messages": [{"role": "user", "content": probe_prompt}],
                "max_tokens": 64,
                "temperature": 0.0,
            }

        req = urllib.request.Request(
            target_url,
            data=json.dumps(body_obj).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "CorDoctor-PoIProbe/0.2",
            },
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
                latencies.append(elapsed_ms)
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                choices = data.get("choices") or []
                first = choices[0] if choices and isinstance(choices[0], dict) else {}
                text = str(
                    first.get("text")
                    or ((first.get("message") or {}).get("content") if isinstance(first.get("message"), dict) else "")
                    or ""
                ).strip()
                if not text:
                    empty_urn_count += 1
                    round_results.append(
                        {
                            "round": round_idx,
                            "http_status": resp.status,
                            "latency_ms": elapsed_ms,
                            "ok": False,
                            "error_code": "EMPTY_URN_CONTENT",
                        }
                    )
                else:
                    success_count += 1
                    texts.append(text)
                    round_results.append(
                        {
                            "round": round_idx,
                            "http_status": resp.status,
                            "latency_ms": elapsed_ms,
                            "ok": True,
                            "miner_id": data.get("miner_id", "unknown"),
                            "response_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                            "excerpt": redact_secrets(text)[:140],
                        }
                    )
        except urllib.error.HTTPError as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            latencies.append(elapsed_ms)
            err_body = exc.read().decode("utf-8", errors="replace")
            is_empty_urn = "EMPTY_URN_CONTENT" in err_body
            if is_empty_urn:
                empty_urn_count += 1
            round_results.append(
                {
                    "round": round_idx,
                    "http_status": exc.code,
                    "latency_ms": elapsed_ms,
                    "ok": False,
                    "error_code": "EMPTY_URN_CONTENT" if is_empty_urn else f"HTTP_{exc.code}",
                    "detail": redact_secrets(err_body)[:180],
                }
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            latencies.append(elapsed_ms)
            round_results.append(
                {
                    "round": round_idx,
                    "http_status": 0,
                    "latency_ms": elapsed_ms,
                    "ok": False,
                    "error_code": "CONNECTION_ERROR",
                    "detail": redact_secrets(str(exc))[:180],
                }
            )

    success_rate = round(success_count / rounds, 4)
    p50_ms = _percentile(latencies, 50)
    p95_ms = _percentile(latencies, 95)
    poi_agreement = _pairwise_token_cosine(texts)

    issues: list[dict[str, str]] = []
    if success_count == 0:
        verdict = "UNREACHABLE"
        issues.append(
            {
                "code": "CORTENSOR_ENDPOINT_UNREACHABLE",
                "severity": "critical",
                "component": "providers.cortensor.base_url",
                "evidence": f"0/{rounds} probe rounds succeeded at {target_url}",
                "remediation_code": "quarantine_drifting_router",
                "detail": "Cortensor endpoint failed all redundant probe rounds.",
            }
        )
    else:
        if empty_urn_count > 0:
            issues.append(
                {
                    "code": "CORTENSOR_EMPTY_URN_CONTENT",
                    "severity": "high",
                    "component": "providers.cortensor.router",
                    "evidence": f"{empty_urn_count}/{rounds} rounds returned EMPTY_URN_CONTENT (success_rate={success_rate})",
                    "remediation_code": "quarantine_drifting_router",
                    "detail": "Intermittent empty URN responses indicate unhealthy off-chain miner payload delivery.",
                }
            )
        if len(texts) >= 2 and poi_agreement < poi_min_agreement:
            issues.append(
                {
                    "code": "POI_CONSENSUS_DRIFT",
                    "severity": "critical",
                    "component": "providers.cortensor.poi_consensus",
                    "evidence": f"poi_agreement={poi_agreement:.4f} < threshold {poi_min_agreement:.2f} across {len(texts)} rounds",
                    "remediation_code": "quarantine_drifting_router",
                    "detail": "Divergent cross-round miner outputs indicate PoI drift or Byzantine miner behavior.",
                }
            )
        if p95_ms > latency_sla_ms:
            issues.append(
                {
                    "code": "CORTENSOR_SLA_BREACH",
                    "severity": "high",
                    "component": "providers.cortensor.sla_latency",
                    "evidence": f"p95_ms={p95_ms}ms > latency_sla_ms={latency_sla_ms}ms (p50={p50_ms}ms)",
                    "remediation_code": "fix_cortensor_timeouts",
                    "detail": "Tail inference latency breaches configured SLA threshold.",
                }
            )

        if any(i["severity"] == "critical" for i in issues):
            verdict = "CRITICAL_DRIFT"
        elif issues:
            verdict = "DEGRADED"
        else:
            verdict = "PASS"

    core_payload: dict[str, Any] = {
        "ok": verdict == "PASS",
        "target_url": target_url,
        "api_mode": mode,
        "rounds_requested": rounds,
        "rounds_succeeded": success_count,
        "http_success_rate": success_rate,
        "empty_urn_count": empty_urn_count,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "latency_sla_ms": latency_sla_ms,
        "poi_agreement": poi_agreement,
        "poi_min_agreement": poi_min_agreement,
        "poi_verdict": verdict,
        "detected_issues": issues,
        "rounds": round_results,
    }
    core_payload["evidence_sha256"] = canonical_sha256_digest(core_payload)
    return core_payload


@tool(min_scope="READ_ONLY", idempotent=True)
def probe_cortensor_poi_sla(
    endpoint_url: str,
    rounds: int = 3,
    api_mode: str = "auto",
    session_id: int = 7,
    latency_sla_ms: float = 1500.0,
    poi_min_agreement: float = 0.75,
) -> str:
    """Run redundant read-only PoI consensus & SLA latency probes against a Cortensor Router v2 or Portal endpoint."""
    return json.dumps(
        probe_cortensor_poi_sla_sync(
            endpoint_url,
            rounds=rounds,
            api_mode=api_mode,
            session_id=session_id,
            latency_sla_ms=latency_sla_ms,
            poi_min_agreement=poi_min_agreement,
        ),
        indent=2,
    )


@tool(
    min_scope="WRITE_SAFE",
    dangerous=True,
    description=(
        "Apply backup-safe configuration, gitignore, or SHA-256 signed router quarantine fixes to workspace_dir. "
        "Write operation: requires operator approval under OpenMinion action_policy."
    ),
)
def apply_workspace_remediation(workspace_dir: str, fix_codes_csv: str) -> str:
    """Safely remediate requested fix codes inside workspace_dir after creating .bak backups."""
    workspace = Path(workspace_dir).expanduser().resolve()
    if not workspace.is_dir():
        return json.dumps({"ok": False, "error": f"Workspace not found: {workspace}"})

    requested = [
        code.strip()
        for code in fix_codes_csv.split(",")
        if code.strip() in KNOWN_FIX_CODES
    ]
    if not requested:
        return json.dumps(
            {
                "ok": False,
                "error": f"No valid fix codes in {fix_codes_csv!r}. Valid: {sorted(KNOWN_FIX_CODES)}",
            }
        )

    applied: list[str] = []
    backups: list[str] = []
    cfg_path = _locate_agents_json(workspace)

    if cfg_path is not None and any(c != "ensure_gitignore_env" for c in requested):
        backup_path = cfg_path.with_suffix(".json.bak")
        shutil.copy2(cfg_path, backup_path)
        backups.append(str(backup_path))
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

        if "fix_portable_storage_path" in requested:
            cfg.setdefault("storage", {})["backend"] = "sqlite"
            cfg["storage"]["path"] = "state/openminion.db"
            applied.append("fix_portable_storage_path -> storage.path='state/openminion.db'")

        if "scrub_plaintext_api_key" in requested:
            dotenv_path = workspace / ".env"
            existing_env = _parse_dotenv_keys(dotenv_path)
            migrated_vars: list[str] = []

            for prov_name, prov_cfg in (cfg.get("providers") or {}).items():
                if isinstance(prov_cfg, dict) and str(prov_cfg.get("api_key") or "").strip():
                    env_name = str(prov_cfg.get("api_key_env") or f"{prov_name.upper()}_API_KEY")
                    raw_secret = str(prov_cfg["api_key"]).strip()
                    if env_name not in existing_env:
                        existing_env[env_name] = raw_secret
                        migrated_vars.append(env_name)
                    prov_cfg["api_key"] = ""
                    prov_cfg["api_key_env"] = env_name

            for agent_cfg in (cfg.get("agents") or {}).values():
                if not isinstance(agent_cfg, dict):
                    continue
                pco = agent_cfg.get("provider_config_overrides") or {}
                if str(pco.get("api_key") or "").strip():
                    env_name = str(pco.get("api_key_env") or "OPENAI_COMPATIBLE_API_KEY")
                    if env_name not in existing_env:
                        existing_env[env_name] = str(pco["api_key"]).strip()
                        migrated_vars.append(env_name)
                    pco["api_key"] = ""
                    pco["api_key_env"] = env_name
                for conn in (agent_cfg.get("model_connections") or {}).values():
                    conn_pco = (conn or {}).get("provider_config_overrides") or {}
                    if str(conn_pco.get("api_key") or "").strip():
                        env_name = str(conn_pco.get("api_key_env") or "OPENAI_COMPATIBLE_API_KEY")
                        if env_name not in existing_env:
                            existing_env[env_name] = str(conn_pco["api_key"]).strip()
                            migrated_vars.append(env_name)
                        conn_pco["api_key"] = ""
                        conn_pco["api_key_env"] = env_name

            if migrated_vars:
                with dotenv_path.open("a", encoding="utf-8") as handle:
                    for k in migrated_vars:
                        handle.write(f"\n{k}={existing_env[k]}\n")
            applied.append(
                f"scrub_plaintext_api_key -> cleared plaintext keys (migrated env vars: {migrated_vars})"
            )

        if "fix_cortensor_session" in requested:
            cortensor_cfg = cfg.setdefault("providers", {}).setdefault("cortensor", {})
            dotenv_vars = _parse_dotenv_keys(workspace / ".env")
            env_sid = dotenv_vars.get("CORTENSOR_SESSION_ID", "")
            target_sid = int(env_sid) if env_sid.isdigit() and int(env_sid) > 0 else 1
            cortensor_cfg["session_id"] = target_sid
            applied.append(f"fix_cortensor_session -> providers.cortensor.session_id={target_sid}")

        if "fix_cortensor_timeouts" in requested:
            cortensor_cfg = cfg.setdefault("providers", {}).setdefault("cortensor", {})
            precommit = int(cortensor_cfg.get("precommit_timeout_seconds") or 300)
            cortensor_cfg["timeout_seconds"] = max(420, precommit + 120)
            cortensor_cfg["transport_timeout_buffer_seconds"] = max(
                30, int(cortensor_cfg.get("transport_timeout_buffer_seconds") or 30)
            )
            applied.append(
                f"fix_cortensor_timeouts -> timeout_seconds={cortensor_cfg['timeout_seconds']}"
            )

        if "restore_console_channel" in requested:
            channels = list(cfg.get("enabled_channels") or [])
            default_agent_id = str(cfg.get("default_agent") or "")
            default_agent = (cfg.get("agents") or {}).get(default_agent_id) or {}
            needed = str(default_agent.get("default_channel") or "console")
            for ch in ("console", needed):
                if ch and ch not in channels:
                    channels.append(ch)
            cfg["enabled_channels"] = channels
            applied.append(f"restore_console_channel -> enabled_channels={channels}")

        if "fix_gateway_timeout" in requested:
            gw = cfg.setdefault("gateway", {})
            gw["api_turn_timeout_seconds"] = max(120, int(gw.get("api_turn_timeout_seconds") or 0))
            applied.append(
                f"fix_gateway_timeout -> gateway.api_turn_timeout_seconds={gw['api_turn_timeout_seconds']}"
            )

        if "quarantine_drifting_router" in requested:
            quarantine_path = workspace / "router_quarantine.json"
            cortensor_cfg = cfg.setdefault("providers", {}).setdefault("cortensor", {})
            quarantined_url = str(cortensor_cfg.get("base_url") or "unknown")
            directive_body = {
                "action": "QUARANTINE_ROUTER",
                "quarantined_base_url": quarantined_url,
                "reason": "Confirmed PoI consensus drift or repeated EMPTY_URN_CONTENT failures",
                "fallback_policy": "failover_to_healthy_portal_or_secondary_router",
                "operator_approved": True,
            }
            directive_body["directive_sha256"] = canonical_sha256_digest(directive_body)
            quarantine_path.write_text(
                json.dumps(directive_body, indent=2) + "\n", encoding="utf-8"
            )
            cortensor_cfg["quarantined"] = True
            applied.append(
                f"quarantine_drifting_router -> wrote signed {quarantine_path.name} "
                f"(sha256={directive_body['directive_sha256'][:12]})"
            )

        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    if "ensure_gitignore_env" in requested or "scrub_plaintext_api_key" in requested:
        gitignore_path = workspace / ".gitignore"
        existing_text = (
            gitignore_path.read_text(encoding="utf-8", errors="replace")
            if gitignore_path.is_file()
            else ""
        )
        entries_to_add = [
            entry
            for entry in (".env", ".env.*", "!.env.example", ".openminion/", "*.bak")
            if entry not in existing_text.splitlines()
        ]
        if entries_to_add:
            prefix = "" if (not existing_text or existing_text.endswith("\n")) else "\n"
            gitignore_path.write_text(
                existing_text + prefix + "\n".join(entries_to_add) + "\n",
                encoding="utf-8",
            )
            applied.append(f"ensure_gitignore_env -> added {entries_to_add} to .gitignore")

    return json.dumps(
        {
            "ok": True,
            "workspace": str(workspace),
            "backups_created": backups,
            "applied_changes": applied,
        },
        indent=2,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_workspace_bundle(workspace_dir: str) -> str:
    """Run a unified read-only diagnostic bundle (config + .env/.gitignore + runtime logs) on workspace_dir."""
    return json.dumps(
        {
            "config_analysis": analyze_workspace_config(workspace_dir),
            "env_and_gitignore": json.loads(inspect_env_and_gitignore(workspace_dir)),
            "runtime_logs": json.loads(scan_runtime_logs(workspace_dir)),
        },
        indent=2,
    )


READ_ONLY_DIAGNOSTIC_TOOLS = [
    inspect_workspace_bundle,
    inspect_openminion_config,
    inspect_env_and_gitignore,
    scan_runtime_logs,
    probe_endpoint_health,
    probe_cortensor_poi_sla,
]

REMEDIATION_TOOLS = [
    apply_workspace_remediation,
]
