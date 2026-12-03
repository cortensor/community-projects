"""OpenMinion @tool definitions for live RPC/Router probing, incident recording, and gated failover staging."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

import httpx
from openminion import tool

from .models import EndpointProbeResult, FailoverPlan, IncidentVerdict
from .store import SentinelStore


def probe_single_endpoint(
    name: str,
    url: str,
    kind: str = "evm_rpc",
    expected_chain_id: int = 0,
    sla_latency_ms: float = 1200.0,
    timeout_seconds: float = 6.0,
) -> EndpointProbeResult:
    """Execute a deterministic HTTP or JSON-RPC health check and compute its SHA-256 evidence digest."""
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.perf_counter()
    http_status = 0
    reachable = False
    block_or_version = ""
    chain_id_match = True
    error_text = ""

    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            if kind == "evm_rpc":
                bn_resp = client.post(
                    url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []},
                )
                http_status = bn_resp.status_code
                bn_data = bn_resp.json()
                raw_hex = str(bn_data.get("result") or "")
                if http_status == 200 and raw_hex.startswith("0x"):
                    reachable = True
                    block_or_version = f"block #{int(raw_hex, 16)}"
                else:
                    error_text = str(bn_data.get("error") or f"unexpected payload status={http_status}")

                if reachable and expected_chain_id > 0:
                    cid_resp = client.post(
                        url,
                        json={"jsonrpc": "2.0", "id": 2, "method": "eth_chainId", "params": []},
                    )
                    cid_hex = str(cid_resp.json().get("result") or "0x0")
                    actual_cid = int(cid_hex, 16) if cid_hex.startswith("0x") else -1
                    chain_id_match = actual_cid == expected_chain_id
                    if not chain_id_match:
                        error_text = f"chain_id mismatch: expected {expected_chain_id}, got {actual_cid}"
            elif kind == "cortensor_router":
                target = url.rstrip("/") + ("/models" if url.rstrip("/").endswith("/v1") else "/v1/models")
                resp = client.get(target)
                http_status = resp.status_code
                if http_status == 200:
                    reachable = True
                    payload = resp.json()
                    models = payload.get("data") or payload.get("models") or []
                    first_id = models[0].get("id", "unknown") if models and isinstance(models[0], dict) else "ready"
                    block_or_version = f"model={first_id} ({len(models)} loaded)"
                else:
                    error_text = f"HTTP {http_status}"
            else:
                resp = client.get(url)
                http_status = resp.status_code
                reachable = 200 <= http_status < 400
                block_or_version = f"HTTP {http_status}"
                if not reachable:
                    error_text = f"HTTP {http_status}"
    except Exception as exc:  # noqa: BLE001 — network probe captures transport error into typed evidence
        error_text = f"{type(exc).__name__}: {exc}"

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if not reachable or not chain_id_match:
        severity = "CRITICAL"
    elif latency_ms > sla_latency_ms:
        severity = "WARN"
    else:
        severity = "OK"

    canonical_evidence = json.dumps(
        {
            "name": name,
            "url": url,
            "kind": kind,
            "reachable": reachable,
            "http_status": http_status,
            "block_or_version": block_or_version,
            "chain_id_match": chain_id_match,
            "severity": severity,
            "checked_at_utc": checked_at,
            "error": error_text,
        },
        sort_keys=True,
        ensure_ascii=True,
    )
    digest = hashlib.sha256(canonical_evidence.encode("utf-8")).hexdigest()
    return EndpointProbeResult(
        name=name,
        url=url,
        kind=kind,
        reachable=reachable,
        http_status=http_status,
        latency_ms=latency_ms,
        block_or_version=block_or_version,
        chain_id_match=chain_id_match,
        severity=severity,
        evidence_sha256=digest,
        checked_at_utc=checked_at,
        error=error_text,
    )


def build_sentinel_tools(
    store: SentinelStore,
    *,
    run_id: str,
    artifacts_dir: Path,
) -> dict[str, Any]:
    """Bind run-scoped @openminion.tool callables backed by SentinelStore and artifacts_dir."""
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    captured_probes: list[EndpointProbeResult] = []
    captured_verdicts: list[IncidentVerdict] = []
    captured_failovers: list[FailoverPlan] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_endpoint_health(
        name: str,
        url: str,
        kind: str = "evm_rpc",
        expected_chain_id: int = 0,
        sla_latency_ms: float = 1200.0,
    ) -> str:
        """Probe a live RPC, Cortensor router, or HTTP endpoint and return JSON telemetry with SHA-256 digest."""
        result = probe_single_endpoint(
            name=name,
            url=url,
            kind=kind,
            expected_chain_id=expected_chain_id,
            sla_latency_ms=sla_latency_ms,
        )
        store.save_probe(run_id, result)
        captured_probes.append(result)
        return result.model_dump_json()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_incident_history(limit: int = 5) -> str:
        """Read recent persisted incident verdicts from the SQLite audit ledger."""
        rows = store.recent_verdicts(limit=max(1, min(int(limit), 20)))
        return json.dumps({"count": len(rows), "verdicts": rows}, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def record_incident_verdict(
        target_name: str,
        severity: str,
        summary: str,
        recommended_action: str,
        evidence_sha256: str,
    ) -> str:
        """Record a normalized incident triage verdict (OK, WARN, or CRITICAL) into SQLite."""
        normalized_sev = severity.strip().upper()
        if normalized_sev not in {"OK", "WARN", "CRITICAL"}:
            normalized_sev = "WARN"
        verdict = IncidentVerdict(
            target_name=target_name.strip(),
            severity=normalized_sev,  # type: ignore[arg-type]
            summary=summary.strip(),
            recommended_action=recommended_action.strip(),
            evidence_sha256=evidence_sha256.strip() or "unverified",
        )
        store.save_verdict(run_id, verdict)
        captured_verdicts.append(verdict)
        return verdict.model_dump_json()

    @tool(dangerous=True)
    def stage_failover_plan(
        degraded_endpoint: str,
        backup_endpoint: str,
        reason: str,
        evidence_sha256: str,
    ) -> str:
        """Stage an operator-approved routing failover artifact on disk for a CRITICAL endpoint."""
        incident_id = f"inc-{uuid4().hex[:10]}"
        created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out_path = artifacts_dir / f"failover-{incident_id}.json"
        plan = FailoverPlan(
            incident_id=incident_id,
            degraded_endpoint=degraded_endpoint.strip(),
            backup_endpoint=backup_endpoint.strip(),
            reason=reason.strip(),
            evidence_sha256=evidence_sha256.strip(),
            operator_approved=True,
            staged_path=str(out_path),
            created_at_utc=created_at,
        )
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        store.save_failover(run_id, plan)
        captured_failovers.append(plan)
        return plan.model_dump_json()

    return {
        "probe_endpoint_health": probe_endpoint_health,
        "query_incident_history": query_incident_history,
        "record_incident_verdict": record_incident_verdict,
        "stage_failover_plan": stage_failover_plan,
        "captured_probes": captured_probes,
        "captured_verdicts": captured_verdicts,
        "captured_failovers": captured_failovers,
    }
