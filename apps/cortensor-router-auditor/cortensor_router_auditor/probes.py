"""Deterministic HTTP probes, tool-schema bloat checker, and SQLite audit ledger."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .models import EndpointProbeResult, SchemaAuditMetrics


def _effective_proxy(target_url: str, proxy_url: str | None) -> str | None:
    if not proxy_url:
        return None
    host = (urlparse(target_url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return None
    return proxy_url


def probe_cortensor_or_openai_endpoint(
    base_url: str,
    *,
    api_key: str | None = None,
    proxy_url: str | None = None,
    timeout_seconds: float = 8.0,
) -> EndpointProbeResult:
    """Probe a Cortensor router or OpenAI-compatible inference endpoint safely."""
    clean_url = base_url.rstrip("/")
    headers: dict[str, str] = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    candidates: list[tuple[str, str]] = []
    if clean_url.endswith("/completions"):
        root = clean_url.rsplit("/api/", 1)[0] if "/api/" in clean_url else clean_url
        candidates.extend([
            (f"{root}/health", "cortensor_v2"),
            (f"{root}/api/v2/status", "cortensor_v2"),
            (f"{root}/api/v1/status", "cortensor_v1"),
            (clean_url, "cortensor_v2"),
        ])
    else:
        candidates.extend([
            (f"{clean_url}/models", "openai_compat"),
            (f"{clean_url}/v1/models", "openai_compat"),
            (f"{clean_url}/health", "cortensor_v2"),
        ])

    last_error: str | None = None
    effective_proxy = _effective_proxy(clean_url, proxy_url)
    with httpx.Client(proxy=effective_proxy, timeout=timeout_seconds, trust_env=effective_proxy is not None) as client:
        for url, mode in candidates:
            t0 = time.perf_counter()
            try:
                resp = client.get(url, headers=headers)
                lat = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code < 500:
                    models: list[str] = []
                    try:
                        body = resp.json()
                        if isinstance(body, dict) and isinstance(body.get("data"), list):
                            models = [str(m.get("id")) for m in body["data"][:10] if isinstance(m, dict) and m.get("id")]
                    except Exception:
                        pass
                    return EndpointProbeResult(
                        target_url=clean_url,
                        reachable=resp.status_code in (200, 401, 403, 405),
                        http_status=resp.status_code,
                        latency_ms=lat,
                        api_mode=mode,  # type: ignore[arg-type]
                        models_detected=models,
                    )
                last_error = f"{url} returned HTTP {resp.status_code}"
            except Exception as exc:
                last_error = f"{url}: {exc}"

    return EndpointProbeResult(
        target_url=clean_url,
        reachable=False,
        latency_ms=0.0,
        api_mode="unreachable",
        error=last_error or "Connection failed",
    )


def audit_tool_schema_budget(tool_schemas: list[dict[str, Any]]) -> SchemaAuditMetrics:
    """Measure serialized tool schema bytes, token estimate, and duplicate schema blocks."""
    serialized = json.dumps(tool_schemas, separators=(",", ":"), ensure_ascii=False)
    total_bytes = len(serialized.encode("utf-8"))
    est_tokens = max(1, total_bytes // 4) if tool_schemas else 0

    seen_hashes: set[str] = set()
    duplicates = 0
    for item in tool_schemas:
        params = item.get("function", {}).get("parameters") or item.get("parameters") or {}
        if isinstance(params, dict):
            # Check repeated $defs / TaskCondition-like nested blocks
            defs = params.get("$defs") or params.get("definitions") or {}
            if isinstance(defs, dict):
                for block in defs.values():
                    h = hashlib.sha256(json.dumps(block, sort_keys=True).encode("utf-8")).hexdigest()
                    if h in seen_hashes:
                        duplicates += 1
                    else:
                        seen_hashes.add(h)

    warnings: list[str] = []
    if est_tokens > 3200:
        warnings.append(f"Tool payload (~{est_tokens} tokens) risks overflowing 4K Cortensor router context.")
    if duplicates > 0:
        warnings.append(f"Detected {duplicates} duplicate nested $defs schema block(s) across tool declarations.")

    return SchemaAuditMetrics(
        tool_count=len(tool_schemas),
        total_schema_bytes=total_bytes,
        estimated_tokens=est_tokens,
        duplicate_schema_blocks=duplicates,
        within_4k_budget=est_tokens <= 3200,
        within_8k_budget=est_tokens <= 6400,
        warnings=warnings,
    )


class AuditLedger:
    """SQLite ledger recording endpoint audits to detect duplicate or degraded runs."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                target_url TEXT NOT NULL,
                provider_mode TEXT NOT NULL,
                health_status TEXT NOT NULL,
                readiness_score INTEGER NOT NULL,
                payload_sha256 TEXT NOT NULL,
                summary TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "AuditLedger":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def record(self, target_url: str, provider_mode: str, health_status: str, readiness_score: int, summary: str) -> str:
        digest = hashlib.sha256(f"{target_url}|{provider_mode}|{health_status}|{readiness_score}|{summary}".encode("utf-8")).hexdigest()
        self._conn.execute(
            "INSERT INTO audits (created_at, target_url, provider_mode, health_status, readiness_score, payload_sha256, summary) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), target_url, provider_mode, health_status, readiness_score, digest, summary),
        )
        self._conn.commit()
        return digest

    def recent_for_target(self, target_url: str, limit: int = 5) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            "SELECT created_at, provider_mode, health_status, readiness_score, payload_sha256, summary FROM audits WHERE target_url = ? ORDER BY id DESC LIMIT ?",
            (target_url, limit),
        )
        cols = ["created_at", "provider_mode", "health_status", "readiness_score", "payload_sha256", "summary"]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
