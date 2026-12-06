"""OpenMinion local manifest plugin for Cortensor Mainnet Alpha cutover workflows."""

import hashlib
import json
import os
import re
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from openminion.tools import (
    Plugin,
    ToolDecl,
    ToolDependencyDecl,
    ToolDependencyStatus,
    ToolFamilySpec,
    build_registrar,
)
from pydantic import BaseModel, Field

_SECRET_PREFIXES = ("ctp_", "gsk_", "sk-", "aiza", "aq.", "github_pat_", "ghp_", "bearer ")
_MAX_PROMPT_CASES = 5


def _looks_like_secret(value: str) -> bool:
    lowered = value.strip().lower()
    if not lowered:
        return False
    return any(lowered.startswith(prefix) for prefix in _SECRET_PREFIXES)


def _probe_httpx(context: Any) -> ToolDependencyStatus:
    del context
    try:
        import httpx

        return ToolDependencyStatus(
            dependency_id="python:httpx",
            state="ready",
            version=getattr(httpx, "__version__", "unknown"),
            message="httpx client available for Cortensor endpoint probing",
        )
    except Exception as exc:  # noqa: BLE001
        return ToolDependencyStatus(
            dependency_id="python:httpx",
            state="missing",
            reason_code="dependency_not_installed",
            message=f"httpx is unavailable: {exc}",
        )


def _auth_headers(api_key_env: str | None) -> tuple[dict[str, str], str | None]:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    env_name = (api_key_env or "").strip()
    if not env_name:
        return headers, None
    if _looks_like_secret(env_name):
        raise ValueError("api_key_env must be an environment variable name, not a secret")
    token = os.environ.get(env_name, "").strip()
    if not token:
        return headers, f"Environment variable {env_name!r} is unset or empty"
    headers["Authorization"] = f"Bearer {token}"
    return headers, None


def _detect_envelope_findings(raw_text: str, content_type: str, url: str) -> list[str]:
    findings: list[str] = []
    if "/api/v1" in url.lower():
        findings.append("url_uses_api_v1_rewritten_to_v2_by_cortensor_adapter")
    if "text/event-stream" in content_type.lower() or raw_text.lstrip().startswith("data:"):
        findings.append("sse_envelope_on_non_streaming_response")
    try:
        parsed = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return findings
    if isinstance(parsed, dict):
        msg = parsed.get("message")
        choices = parsed.get("choices")
        if isinstance(msg, str) and msg.strip() and isinstance(choices, list) and choices:
            findings.append("benign_top_level_message_triggers_cortensor_provider_error")
        data_obj = parsed.get("data")
        if isinstance(data_obj, dict) and isinstance(data_obj.get("choices"), list):
            findings.append("nested_gateway_data_choices_envelope")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            first_choice = choices[0]
            msg_obj = first_choice.get("message")
            if isinstance(msg_obj, dict):
                content_val = str(msg_obj.get("content") or "").strip()
                reasoning_val = str(
                    msg_obj.get("reasoning") or msg_obj.get("reasoning_content") or ""
                ).strip()
                if (
                    first_choice.get("finish_reason") == "length"
                    and not content_val
                    and reasoning_val
                ):
                    findings.append("reasoning_budget_exhausted_empty_content")
        lowered = raw_text.lower()
        if "urn:blob" in lowered or "off-chain result" in lowered:
            findings.append("cortensor_offchain_urn_pending")
    return findings


class ProbeEndpointArgs(BaseModel):
    base_url: str = Field(..., description="Target Portal, Router, or OpenAI-compatible base URL.")
    mode: Literal["auto", "openai_chat", "cortensor_completion"] = "auto"
    model: str = "gpt-oss-20b"
    api_key_env: str | None = Field(
        default=None,
        description="Optional env var name holding a Bearer token (never pass a raw key).",
    )
    session_id: int = 1
    timeout_seconds: float = 15.0
    send_completion: bool = True


class CheckToolFidelityArgs(BaseModel):
    base_url: str = Field(..., description="Target OpenAI-compatible or Cortensor Router URL.")
    model: str = Field(..., description="Model ID to probe.")
    api_key_env: str | None = None
    runs: int = Field(default=3, ge=1, le=_MAX_PROMPT_CASES)
    timeout_seconds: float = 20.0


class AuditPostureArgs(BaseModel):
    config_path: str = Field(..., description="Path to OpenMinion agents.json file.")


class WriteCutoverProfileArgs(BaseModel):
    output_dir: str = Field(..., description="Directory where cutover artifacts are written.")
    target_mode: Literal["cortensor-portal", "cortensor-router"] = "cortensor-portal"
    base_url: str = "https://api.cortensor.app/v1"
    model: str = "oss-20b"
    api_key_env: str = "CORTENSOR_API_KEY"
    session_ids: list[int] = Field(default_factory=lambda: [1, 2])
    timeout_seconds: int = 120
    source_config_path: str | None = None


def probe_endpoint(args: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    import httpx

    parsed_args = ProbeEndpointArgs.model_validate(args)
    headers, env_warning = _auth_headers(parsed_args.api_key_env)
    base = parsed_args.base_url.rstrip("/")
    parsed_url = urlparse(base)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError(f"Invalid base_url: {parsed_args.base_url!r}")

    effective_mode = parsed_args.mode
    if effective_mode == "auto":
        effective_mode = (
            "cortensor_completion"
            if base.lower().endswith("/completions")
            and not base.lower().endswith("/chat/completions")
            else "openai_chat"
        )

    result: dict[str, Any] = {
        "base_url": base,
        "effective_mode": effective_mode,
        "model": parsed_args.model,
        "env_warning": env_warning,
        "models_probe": None,
        "completion_probe": None,
        "findings": [],
    }
    findings: list[str] = []

    with httpx.Client(timeout=parsed_args.timeout_seconds, trust_env=False) as client:
        if effective_mode == "openai_chat":
            models_url = (
                base[: -len("/chat/completions")] + "/models"
                if base.lower().endswith("/chat/completions")
                else f"{base}/models"
            )
            t0 = time.perf_counter()
            try:
                mr = client.get(models_url, headers=headers)
                result["models_probe"] = {
                    "url": models_url,
                    "status_code": mr.status_code,
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            except Exception as exc:  # noqa: BLE001
                result["models_probe"] = {"url": models_url, "error": str(exc)}

        if parsed_args.send_completion:
            if effective_mode == "cortensor_completion":
                post_url = base if base.lower().endswith("/completions") else f"{base}/completions"
                body: dict[str, Any] = {
                    "model": parsed_args.model,
                    "prompt": 'Return only valid JSON: {"ok": true}',
                    "session_id": parsed_args.session_id,
                    "max_tokens": 256,
                    "stream": False,
                }
            else:
                post_url = (
                    base
                    if base.lower().endswith("/chat/completions")
                    else f"{base}/chat/completions"
                )
                body = {
                    "model": parsed_args.model,
                    "messages": [{"role": "user", "content": 'Return only JSON: {"ok": true}'}],
                    "max_tokens": 256,
                    "stream": False,
                }

            t1 = time.perf_counter()
            try:
                cr = client.post(post_url, headers=headers, json=body)
                latency_ms = int((time.perf_counter() - t1) * 1000)
                ctype = cr.headers.get("content-type", "")
                findings.extend(_detect_envelope_findings(cr.text, ctype, post_url))
                result["completion_probe"] = {
                    "url": post_url,
                    "status_code": cr.status_code,
                    "latency_ms": latency_ms,
                    "content_type": ctype,
                    "body_preview": cr.text[:240],
                }
            except Exception as exc:  # noqa: BLE001
                result["completion_probe"] = {"url": post_url, "error": str(exc)}

    result["findings"] = sorted(set(findings))
    return result


def _extract_choice_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0] if isinstance(choices[0], dict) else {}
    msg = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = msg.get("content") or first.get("text") or ""
    return str(content).strip()


def _parse_json_object(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"<thought>.*?</thought>", "", text, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, TypeError, ValueError):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, TypeError, ValueError):
            return None


def check_tool_fidelity(args: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    import httpx

    parsed_args = CheckToolFidelityArgs.model_validate(args)
    headers, env_warning = _auth_headers(parsed_args.api_key_env)
    base = parsed_args.base_url.rstrip("/")
    is_completion = base.lower().endswith("/completions") and not base.lower().endswith(
        "/chat/completions"
    )
    post_url = (
        base
        if (base.lower().endswith("/chat/completions") or is_completion)
        else f"{base}/chat/completions"
    )

    prompt = 'Respond with only valid JSON matching {"status":"ready","sum":42} for 17 + 25.'
    latencies: list[int] = []
    valid_json_count = 0
    exact_sum_count = 0
    thought_tag_hits = 0
    errors: list[str] = []
    answers: list[str] = []

    with httpx.Client(timeout=parsed_args.timeout_seconds, trust_env=False) as client:
        for idx in range(parsed_args.runs):
            body: dict[str, Any] = (
                {
                    "model": parsed_args.model,
                    "prompt": prompt,
                    "session_id": idx + 1,
                    "max_tokens": 1024,
                    "stream": False,
                }
                if is_completion
                else {
                    "model": parsed_args.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 1024,
                    "stream": False,
                }
            )
            t0 = time.perf_counter()
            try:
                resp = client.post(post_url, headers=headers, json=body)
                latencies.append(int((time.perf_counter() - t0) * 1000))
                if resp.status_code >= 400:
                    errors.append(f"run_{idx + 1}: HTTP {resp.status_code}")
                    continue
                payload = resp.json()
                text = _extract_choice_content(payload)
                if "<thought>" in text:
                    thought_tag_hits += 1
                parsed = _parse_json_object(text)
                if parsed is not None:
                    valid_json_count += 1
                    if parsed.get("sum") == 42:
                        exact_sum_count += 1
                    answers.append(json.dumps(parsed, sort_keys=True))
                else:
                    answers.append(text[:80])
            except Exception as exc:  # noqa: BLE001
                errors.append(f"run_{idx + 1}: {exc}")

    agreement_ratio = 0.0
    if answers:
        most_common = max(answers.count(item) for item in set(answers))
        agreement_ratio = round(most_common / len(answers), 3)

    return {
        "post_url": post_url,
        "model": parsed_args.model,
        "runs": parsed_args.runs,
        "env_warning": env_warning,
        "valid_json_rate": round(valid_json_count / parsed_args.runs, 3),
        "exact_answer_rate": round(exact_sum_count / parsed_args.runs, 3),
        "poi_agreement_ratio": agreement_ratio,
        "thought_tag_hits": thought_tag_hits,
        "latency_ms_p50": int(statistics.median(latencies)) if latencies else None,
        "latency_ms_max": max(latencies) if latencies else None,
        "errors": errors,
    }


def audit_posture(args: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    parsed_args = AuditPostureArgs.model_validate(args)
    path = Path(parsed_args.config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    providers = raw.get("providers") or {}
    agents = raw.get("agents") or {}
    enabled_plugins = raw.get("enabled_plugins") or []
    issues: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    for pname, pcfg in providers.items():
        if not isinstance(pcfg, dict):
            continue
        raw_key = str(pcfg.get("api_key") or "").strip()
        if raw_key:
            issues.append(
                {
                    "code": "plaintext_api_key",
                    "owner": f"providers.{pname}.api_key",
                    "detail": "Plaintext api_key found in config; use api_key_env instead.",
                }
            )
        timeout = pcfg.get("timeout_seconds", 60)
        if (
            (pname == "cortensor" or "gemma" in str(pcfg.get("model", "")).lower())
            and isinstance(timeout, (int, float))
            and timeout < 90
        ):
                warnings.append(
                    {
                        "code": "low_timeout_for_reasoning_or_router",
                        "owner": f"providers.{pname}.timeout_seconds",
                        "detail": f"timeout_seconds={timeout} is tight for Gemma 4 / Cortensor Router; recommend >= 90s.",
                    }
                )
        if pname == "cortensor":
            url = str(pcfg.get("base_url") or "")
            if "/api/v1" in url.lower():
                warnings.append(
                    {
                        "code": "legacy_v1_router_url",
                        "owner": "providers.cortensor.base_url",
                        "detail": "CortensorProvider rewrites /api/v1 to /api/v2 automatically; prefer explicit /api/v2/completions.",
                    }
                )
            sessions = pcfg.get("session_ids") or []
            dedicated = pcfg.get("dedicated_session_ids") or []
            if not sessions and not dedicated and not pcfg.get("session_id"):
                issues.append(
                    {
                        "code": "missing_cortensor_session_ids",
                        "owner": "providers.cortensor",
                        "detail": "Configure session_id or session_ids for Router completion failover.",
                    }
                )

    if "cortensor_bridge" not in enabled_plugins:
        warnings.append(
            {
                "code": "plugin_not_enabled",
                "owner": "enabled_plugins",
                "detail": "cortensor_bridge is not listed in enabled_plugins.",
            }
        )

    return {
        "config_path": str(path),
        "default_agent": raw.get("default_agent"),
        "agent_count": len(agents),
        "enabled_plugins": enabled_plugins,
        "ready": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
    }


def _preview_cutover(args: dict[str, Any]) -> str:
    return (
        f"Write Cortensor {args.get('target_mode', 'cortensor-portal')} profile "
        f"(model={args.get('model')}, url={args.get('base_url')}) into {args.get('output_dir')}"
    )


def write_cutover_profile(args: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    parsed_args = WriteCutoverProfileArgs.model_validate(args)
    for field_name, val in (
        ("api_key_env", parsed_args.api_key_env),
        ("base_url", parsed_args.base_url),
        ("model", parsed_args.model),
    ):
        if _looks_like_secret(val):
            raise ValueError(f"Refusing to write secret-like value in {field_name}")

    out_dir = Path(parsed_args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target_cfg = out_dir / "agents.cortensor.json"
    if target_cfg.exists():
        backup_path = out_dir / f"agents.cortensor.bak.{int(time.time())}.json"
        backup_path.write_text(target_cfg.read_text(encoding="utf-8"), encoding="utf-8")

    if parsed_args.source_config_path and Path(parsed_args.source_config_path).exists():
        config_data = json.loads(
            Path(parsed_args.source_config_path).read_text(encoding="utf-8")
        )
    else:
        config_data = {
            "default_agent": "default",
            "agents": {
                "default": {
                    "name": "default",
                    "default_channel": "console",
                    "provider": "openai"
                    if parsed_args.target_mode == "cortensor-portal"
                    else "cortensor",
                }
            },
            "providers": {},
            "enabled_plugins": ["cortensor_bridge"],
        }

    providers = config_data.setdefault("providers", {})
    if parsed_args.target_mode == "cortensor-portal":
        providers["openai"] = {
            "model": parsed_args.model,
            "api_key": "",
            "api_key_env": parsed_args.api_key_env,
            "base_url": parsed_args.base_url,
            "timeout_seconds": parsed_args.timeout_seconds,
            "tool_call_strategy": "hybrid",
        }
        provider_key = "openai"
    else:
        providers["cortensor"] = {
            "model": parsed_args.model,
            "api_key": "",
            "api_key_env": parsed_args.api_key_env,
            "base_url": parsed_args.base_url,
            "timeout_seconds": max(parsed_args.timeout_seconds, 120),
            "api_mode": "auto",
            "session_id": parsed_args.session_ids[0] if parsed_args.session_ids else 1,
            "session_ids": parsed_args.session_ids,
            "session_pool": "auto",
            "tool_call_strategy": "hybrid",
            "empty_result_max_attempts": 3,
        }
        provider_key = "cortensor"

    agents = config_data.setdefault("agents", {})
    default_name = str(config_data.get("default_agent") or "default")
    default_agent = agents.setdefault(default_name, {"name": default_name})
    default_agent["provider"] = provider_key
    enabled_plugins = list(config_data.get("enabled_plugins") or [])
    if "cortensor_bridge" not in enabled_plugins:
        enabled_plugins.append("cortensor_bridge")
    config_data["enabled_plugins"] = enabled_plugins

    cfg_text = json.dumps(config_data, indent=2) + "\n"
    target_cfg.write_text(cfg_text, encoding="utf-8")

    env_example = out_dir / ".env.cortensor.example"
    env_example.write_text(
        f"# Copy and populate before running OpenMinion\n{parsed_args.api_key_env}=your-key-here\n",
        encoding="utf-8",
    )

    cfg_sha256 = hashlib.sha256(cfg_text.encode("utf-8")).hexdigest()
    receipt = {
        "generated_at": datetime.now(UTC).isoformat(),
        "target_mode": parsed_args.target_mode,
        "provider_key": provider_key,
        "config_path": str(target_cfg),
        "env_example_path": str(env_example),
        "config_sha256": cfg_sha256,
    }
    receipt_path = out_dir / "cutover_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    receipt["receipt_path"] = str(receipt_path)
    return receipt


_HTTPX_DEP = (ToolDependencyDecl(dependency_id="python:httpx", probe=_probe_httpx),)

REGISTRAR = build_registrar(
    ToolFamilySpec(
        module_id="cortensor_bridge",
        tools=(
            ToolDecl(
                name="plugin.cortensor_bridge.probe_endpoint",
                args_model=ProbeEndpointArgs,
                handler=probe_endpoint,
                description="Probe a Cortensor Portal, Router, or OpenAI-compatible endpoint for readiness and envelope quirks.",
                min_scope="READ_ONLY",
                idempotent=True,
                dependencies=_HTTPX_DEP,
            ),
            ToolDecl(
                name="plugin.cortensor_bridge.check_tool_fidelity",
                args_model=CheckToolFidelityArgs,
                handler=check_tool_fidelity,
                description="Run a bounded multi-prompt structured JSON and PoI consistency check against an endpoint.",
                min_scope="READ_ONLY",
                idempotent=True,
                dependencies=_HTTPX_DEP,
            ),
            ToolDecl(
                name="plugin.cortensor_bridge.audit_posture",
                args_model=AuditPostureArgs,
                handler=audit_posture,
                description="Audit an OpenMinion agents.json file for Cortensor Mainnet Alpha readiness and secret hygiene.",
                min_scope="READ_ONLY",
                idempotent=True,
            ),
            ToolDecl(
                name="plugin.cortensor_bridge.write_cutover_profile",
                args_model=WriteCutoverProfileArgs,
                handler=write_cutover_profile,
                description="Write a backup-safe Cortensor Portal/Router agents.json, .env example, and SHA-256 receipt.",
                min_scope="WRITE_SAFE",
                dangerous=True,
                confirmation_preview=_preview_cutover,
            ),
        ),
    )
)


class CortensorBridgePlugin(Plugin):
    """Manifest plugin declaring Cortensor Mainnet Alpha cutover tools."""

    name = "cortensor-bridge"
