"""Strict Pydantic models for CronProof Minion probes, invariants, receipts, and verdicts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ProbeTarget(BaseModel):
    """Monitoring target and its deterministic ProofCron invariant contract."""

    name: str = Field(..., min_length=1)
    url: str = Field(..., min_length=1)
    expected_status: int = 200
    required_json_keys: list[str] = Field(default_factory=lambda: ["status", "miners", "updated_at"])
    max_latency_ms: int = 3000
    max_age_seconds: int = 3600
    allow_private_hosts: bool = False


class ProbeSnapshot(BaseModel):
    """Observed HTTP HEAD + GET evidence captured through OpenMinion's fetch plugin."""

    url: str
    head_ok: bool
    head_status: int | None = None
    head_content_length: int | None = None
    head_error: str | None = None
    get_ok: bool
    get_status: int | None = None
    latency_ms: int
    content_type: str = ""
    body_bytes: int = 0
    body_sha256: str = ""
    body_preview: str = ""
    parsed_json: dict[str, Any] | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class InvariantCheckResult(BaseModel):
    """Result of one deterministic ProofCron invariant assertion."""

    name: str
    passed: bool
    detail: str
    severity: Literal["info", "warning", "high", "critical"] = "high"


class InvariantReport(BaseModel):
    """Aggregated deterministic ProofCron invariant evaluation."""

    target_name: str
    url: str
    pre_run_commitment_sha256: str
    all_passed: bool
    silent_failure_detected: bool
    retryable: bool = False
    failed_invariants: list[str] = Field(default_factory=list)
    checks: list[InvariantCheckResult] = Field(default_factory=list)


class SignedReceipt(BaseModel):
    """Tamper-evident hash-chained and HMAC-signed ProofCron execution receipt."""

    receipt_id: str
    run_id: str
    target_name: str
    url: str
    timestamp_utc: str
    pre_run_commitment_sha256: str
    observation_sha256: str
    verdict_status: str
    all_passed: bool
    silent_failure_detected: bool
    previous_receipt_hash: str
    receipt_hash: str
    signature_hmac_sha256: str


class GroundingFinding(BaseModel):
    """Single TraceVault bidirectional grounding discrepancy."""

    direction: Literal["forward_drop", "reverse_ungrounded"]
    severity: Literal["warning", "high", "critical"]
    claim_or_fact: str
    reason: str


class GroundingAuditReport(BaseModel):
    """TraceVault bidirectional compaction & reverse claim-grounding report."""

    passed: bool
    total_facts_checked: int
    facts_preserved: int
    forward_drops: int
    reverse_ungrounded_claims: int
    findings: list[GroundingFinding] = Field(default_factory=list)


class IncidentVerdict(BaseModel):
    """Strict structured output returned by OpenMinion's TriageAgent."""

    status: Literal["healthy", "degraded", "silent_failure", "retryable_outage", "critical"]
    severity: Literal["none", "low", "medium", "high", "critical"]
    root_cause: str = Field(..., min_length=1)
    recommended_action: str = Field(..., min_length=1)
    handoff_summary: str = Field(..., min_length=1)
    evidence_citations: list[str] = Field(default_factory=list)
    receipt_hash_prefix: str = Field(..., min_length=8)


class CronProofRunOutcome(BaseModel):
    """Complete end-to-end outcome of one scheduled CronProof Minion monitoring cycle."""

    run_id: str
    provider_mode: str
    model: str
    scenario: str
    scheduler_run_state: str
    scheduler_attempts: int
    probe: ProbeSnapshot
    invariants: InvariantReport
    receipt: SignedReceipt
    verdict: IncidentVerdict
    grounding_audit: GroundingAuditReport
    tools_used: list[str] = Field(default_factory=list)
    handoff_occurred: bool = False
    elapsed_ms: int = 0
