"""Typed Pydantic models for CortensorSentinel telemetry, incident verdicts, and failover artifacts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EndpointTarget(BaseModel):
    name: str
    url: str
    kind: Literal["evm_rpc", "cortensor_router", "http_health"] = "evm_rpc"
    expected_chain_id: int | None = None
    sla_latency_ms: float = 1200.0


class EndpointProbeResult(BaseModel):
    name: str
    url: str
    kind: str
    reachable: bool
    http_status: int
    latency_ms: float
    block_or_version: str = ""
    chain_id_match: bool = True
    severity: Literal["OK", "WARN", "CRITICAL"]
    evidence_sha256: str
    checked_at_utc: str
    error: str = ""


class IncidentVerdict(BaseModel):
    target_name: str
    severity: Literal["OK", "WARN", "CRITICAL"]
    summary: str
    recommended_action: str
    evidence_sha256: str


class AuditorReview(BaseModel):
    approved: bool
    rationale: str
    risk_notes: list[str] = Field(default_factory=list)


class FailoverPlan(BaseModel):
    incident_id: str
    degraded_endpoint: str
    backup_endpoint: str
    reason: str
    evidence_sha256: str
    operator_approved: bool
    staged_path: str
    created_at_utc: str


class SentinelRunReceipt(BaseModel):
    run_id: str
    session_id: str
    provider_label: str
    model_name: str
    agent_text: str
    subagent_review: str
    probes: list[EndpointProbeResult]
    verdicts: list[IncidentVerdict]
    failover_plan: FailoverPlan | None = None
    approval_events: list[dict[str, object]] = Field(default_factory=list)
    runtime_diagnostics: dict[str, object] = Field(default_factory=dict)
    stats: dict[str, object] = Field(default_factory=dict)
    elapsed_ms: float
