"""Deterministic Cortensor/OpenMinion config hygiene scanner and PoI consensus engine."""

from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
import re
import statistics
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from cortensor_poi_sentinel.models import (
    ConfigHygieneFinding,
    ConsensusMetrics,
    MinerSample,
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{10,})\b"), "sk-***REDACTED***"),
    (re.compile(r"\b(cor_[A-Za-z0-9_-]{8,})\b"), "cor_***REDACTED***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._-]{8,}", re.IGNORECASE), r"\1***REDACTED***"),
    (
        re.compile(
            r"((?:CORTENSOR|OPENAI|OPENROUTER|GROQ|ANTHROPIC|CEREBRAS)_API_KEY\s*[=:]\s*['\"]?)([^'\"\s#]{6,})(['\"]?)",
            re.IGNORECASE,
        ),
        r"\1***REDACTED***\3",
    ),
)

_ENV_PLACEHOLDER_PREFIXES = ("${", "env:", "your_", "example", "changeme", "<")


def redact_secrets(text: str) -> str:
    """Redact API tokens and Bearer headers before sending text to models or reports."""
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def _is_placeholder_secret(value: str) -> bool:
    stripped = value.strip()
    if not stripped or "***REDACTED***" in stripped:
        return True
    lowered = stripped.lower()
    return lowered.startswith(_ENV_PLACEHOLDER_PREFIXES)


def scan_workspace_hygiene(workspace_dir: str | Path) -> list[ConfigHygieneFinding]:
    """Inspect a project directory for OpenMinion 0.1.x & Cortensor config risks."""
    root = Path(workspace_dir).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Workspace directory does not exist: {root}")

    findings: list[ConfigHygieneFinding] = []
    for env_path in _iter_matching_files(root, (".env", ".env.local", ".env.example")):
        findings.extend(_scan_env_file(env_path, root))

    for json_path in _iter_matching_files(root, ("agents.json", "openminion.json", "config.json")):
        findings.extend(_scan_json_config(json_path, root))

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        findings.extend(_scan_pyproject(pyproject, root))

    return findings


def _iter_matching_files(root: Path, filenames: tuple[str, ...]) -> list[Path]:
    matched: list[Path] = []
    skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
    for path in sorted(root.rglob("*")):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_file() and path.name in filenames:
            matched.append(path)
    return matched


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _scan_env_file(env_path: Path, root: Path) -> list[ConfigHygieneFinding]:
    findings: list[ConfigHygieneFinding] = []
    rel_path = _rel(env_path, root)
    is_example = env_path.name.endswith(".example")
    content = env_path.read_text(encoding="utf-8", errors="replace")

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        value_unquoted = value.strip("'\"")

        if key == "OPENMINION_DISABLE_SECURITY_POLICY" and value_unquoted.lower() in {
            "1",
            "true",
            "yes",
        }:
            findings.append(
                ConfigHygieneFinding(
                    severity="CRITICAL",
                    rule_id="SEC-DISABLE-POLICY",
                    file_path=f"{rel_path}:{line_no}",
                    message="OPENMINION_DISABLE_SECURITY_POLICY is enabled, bypassing action policy gates.",
                    remediation="Remove OPENMINION_DISABLE_SECURITY_POLICY or set it to false.",
                )
            )

        if key.endswith("_API_KEY") and not is_example and not _is_placeholder_secret(value_unquoted):
            findings.append(
                ConfigHygieneFinding(
                    severity="HIGH",
                    rule_id="SEC-PLAINTEXT-ENV-KEY",
                    file_path=f"{rel_path}:{line_no}",
                    message=f"Live-looking credential detected in {key} ({redact_secrets(line)}).",
                    remediation="Store live secrets outside the repository and commit only .env.example placeholders.",
                )
            )
    return findings


def _scan_json_config(json_path: Path, root: Path) -> list[ConfigHygieneFinding]:
    findings: list[ConfigHygieneFinding] = []
    rel_path = _rel(json_path, root)
    try:
        data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        findings.append(
            ConfigHygieneFinding(
                severity="HIGH",
                rule_id="CFG-INVALID-JSON",
                file_path=rel_path,
                message=f"Invalid JSON in configuration file: {exc.msg}",
                remediation="Fix JSON syntax so OpenMinion ConfigManager can load it cleanly.",
            )
        )
        return findings

    if not isinstance(data, dict):
        return findings

    providers = data.get("providers")
    if isinstance(providers, dict) and isinstance(providers.get("cortensor"), dict):
        findings.extend(_check_cortensor_block(providers["cortensor"], rel_path))

    for profile in data.get("profiles", []) if isinstance(data.get("profiles"), list) else []:
        if isinstance(profile, dict) and str(profile.get("provider", "")).lower() == "cortensor":
            findings.extend(_check_cortensor_block(profile, rel_path))

    return findings


def _check_cortensor_block(block: dict[str, Any], rel_path: str) -> list[ConfigHygieneFinding]:
    findings: list[ConfigHygieneFinding] = []
    api_key = str(block.get("api_key", "") or "").strip()
    if api_key and not _is_placeholder_secret(api_key):
        findings.append(
            ConfigHygieneFinding(
                severity="CRITICAL",
                rule_id="SEC-INLINE-CORTENSOR-KEY",
                file_path=rel_path,
                message=f"Inline Cortensor api_key present ({redact_secrets(api_key)}).",
                remediation="Replace inline api_key with api_key_env='CORTENSOR_API_KEY' or auth_ref='env:CORTENSOR_API_KEY'.",
            )
        )

    base_url = str(block.get("base_url", "") or "").strip()
    api_mode = str(block.get("api_mode", "auto") or "auto").strip().lower()
    if base_url:
        parsed_path = urlparse(base_url).path.strip().lower()
        if "/api/v1" in parsed_path:
            findings.append(
                ConfigHygieneFinding(
                    severity="MEDIUM",
                    rule_id="CORTENSOR-LEGACY-V1-URL",
                    file_path=rel_path,
                    message="Cortensor base_url uses /api/v1; OpenMinion 0.1.26 rewrites it to /api/v2 implicitly.",
                    remediation="Update base_url explicitly to /api/v2/completions or /v1/chat/completions.",
                )
            )
        if api_mode == "auto" and parsed_path.endswith("/chat/completions"):
            findings.append(
                ConfigHygieneFinding(
                    severity="MEDIUM",
                    rule_id="OPENMINION-AUTOMODE-CHAT-TRAP",
                    file_path=rel_path,
                    message=(
                        "api_mode='auto' with a /chat/completions URL triggers OpenMinion's "
                        "endswith('/completions') heuristic and routes to cortensor_completion mode."
                    ),
                    remediation="Set api_mode='openai_chat' explicitly when pointing Cortensor at /chat/completions.",
                )
            )

    if "timeout_seconds" not in block:
        findings.append(
            ConfigHygieneFinding(
                severity="LOW",
                rule_id="CORTENSOR-MISSING-TIMEOUT",
                file_path=rel_path,
                message="Cortensor profile omits explicit timeout_seconds.",
                remediation="Set timeout_seconds (e.g. 60-420) and result_wait_attempts deterministically.",
            )
        )
    return findings


def _scan_pyproject(pyproject_path: Path, root: Path) -> list[ConfigHygieneFinding]:
    findings: list[ConfigHygieneFinding] = []
    text = pyproject_path.read_text(encoding="utf-8", errors="replace")
    rel_path = _rel(pyproject_path, root)
    match = re.search(r'["\']openminion([^"\']*)["\']', text)
    if match:
        spec = match.group(1).strip()
        if not spec or not spec.startswith("=="):
            findings.append(
                ConfigHygieneFinding(
                    severity="LOW",
                    rule_id="DEP-UNPINNED-OPENMINION",
                    file_path=rel_path,
                    message=f"openminion dependency is not exact-pinned ('openminion{spec}').",
                    remediation="Pin openminion==0.1.26 for reproducible Hackathon #5 builds.",
                )
            )
    return findings


def extract_json_dict(text: str) -> dict[str, Any] | None:
    """Extract the first JSON object from raw model text, if present."""
    stripped = text.strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for idx, char in enumerate(stripped):
        if char != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(stripped[idx:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _extract_choice_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        choice = choices[0]
        msg = choice.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg["content"].strip()
        for key in ("text", "output_text"):
            if isinstance(choice.get(key), str) and choice[key].strip():
                return choice[key].strip()
    for key in ("output_text", "text"):
        if isinstance(payload.get(key), str) and payload[key].strip():
            return payload[key].strip()
    return ""


def probe_endpoint(
    *,
    endpoint: str,
    prompt: str,
    model: str = "gpt-oss-20b",
    session_id: int = 1,
    api_key: str = "",
    expected_keys: list[str] | None = None,
    timeout_seconds: float = 15.0,
) -> MinerSample:
    """Send one deterministic PoI probe to a Cortensor completion or OpenAI chat endpoint."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    is_chat = urlparse(endpoint).path.rstrip("/").endswith("/chat/completions")
    body: dict[str, Any]
    if is_chat:
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
            "max_tokens": 512,
        }
    else:
        body = {
            "model": model,
            "session_id": int(session_id),
            "prompt": prompt,
            "temperature": 0.0,
            "max_tokens": 512,
            "stream": False,
        }

    started = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.post(endpoint, json=body, headers=headers)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
    except Exception as exc:  # noqa: BLE001
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return MinerSample(
            endpoint=endpoint,
            model=model,
            session_id=session_id,
            latency_ms=latency_ms,
            status_code=0,
            error=redact_secrets(str(exc)),
        )

    if response.status_code >= 400:
        return MinerSample(
            endpoint=endpoint,
            model=model,
            session_id=session_id,
            latency_ms=latency_ms,
            status_code=response.status_code,
            error=f"HTTP {response.status_code}: {redact_secrets(response.text[:240])}",
        )

    try:
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        return MinerSample(
            endpoint=endpoint,
            model=model,
            session_id=session_id,
            latency_ms=latency_ms,
            status_code=response.status_code,
            error=f"Invalid JSON response: {exc}",
        )

    text = _extract_choice_text(payload if isinstance(payload, dict) else {})
    parsed_json = extract_json_dict(text)
    required = list(expected_keys or [])
    schema_valid = bool(text) and (
        not required or (parsed_json is not None and all(k in parsed_json for k in required))
    )
    return MinerSample(
        endpoint=endpoint,
        model=model,
        session_id=session_id,
        latency_ms=latency_ms,
        status_code=response.status_code,
        output_text=redact_secrets(text),
        parsed_json=parsed_json,
        schema_valid=schema_valid,
    )


def _canonical_sample_answer(sample: MinerSample) -> str:
    if sample.parsed_json is not None:
        return json.dumps(sample.parsed_json, sort_keys=True, ensure_ascii=True)
    return " ".join(sample.output_text.strip().lower().split())


def compute_consensus(samples: list[MinerSample]) -> ConsensusMetrics:
    """Compute PoI majority agreement, schema conformance, and latency percentiles."""
    if not samples:
        return ConsensusMetrics(
            sample_count=0,
            successful_count=0,
            agreement_ratio=0.0,
            majority_value="",
            median_latency_ms=0.0,
            p95_latency_ms=0.0,
            schema_pass_rate=0.0,
            drift_detected=True,
        )

    successful = [s for s in samples if s.error is None and s.output_text]
    latencies = sorted(s.latency_ms for s in samples)
    median_lat = round(float(statistics.median(latencies)), 2)
    p95_index = min(len(latencies) - 1, max(0, math.ceil(0.95 * (len(latencies) - 1))))
    p95_lat = round(float(latencies[p95_index]), 2)

    if not successful:
        return ConsensusMetrics(
            sample_count=len(samples),
            successful_count=0,
            agreement_ratio=0.0,
            majority_value="",
            median_latency_ms=median_lat,
            p95_latency_ms=p95_lat,
            schema_pass_rate=0.0,
            drift_detected=True,
        )

    canonical_answers = [_canonical_sample_answer(s) for s in successful]
    counts = Counter(canonical_answers)
    majority_value, majority_count = counts.most_common(1)[0]
    agreement_ratio = round(majority_count / len(samples), 4)
    schema_pass_rate = round(
        sum(1 for s in successful if s.schema_valid) / len(samples), 4
    )
    drift_detected = len(counts) > 1 or len(successful) < len(samples)

    return ConsensusMetrics(
        sample_count=len(samples),
        successful_count=len(successful),
        agreement_ratio=agreement_ratio,
        majority_value=majority_value,
        median_latency_ms=median_lat,
        p95_latency_ms=p95_lat,
        schema_pass_rate=schema_pass_rate,
        drift_detected=drift_detected,
    )
