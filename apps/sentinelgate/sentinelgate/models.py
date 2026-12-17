"""Typed Pydantic contracts for SentinelGate (OpenMinion 0.1 SDK)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
GateDecision = Literal["APPROVE", "REQUIRE_HUMAN_APPROVAL", "BLOCK"]


class SecurityFinding(BaseModel):
    """Single deterministic or agent-verified security/release finding."""

    id: str
    category: Literal[
        "SECRET_LEAK",
        "INJECTION",
        "DESTRUCTIVE_MIGRATION",
        "PRIVILEGE_ESCALATION",
        "SUPPLY_CHAIN",
        "POLICY_COMPLIANCE",
    ]
    severity: Severity
    file_path: str
    line: int | None = None
    title: str
    evidence: str
    remediation: str
    deterministic: bool = True


class ReleaseVerdict(BaseModel):
    """Structured Pydantic output returned by the OpenMinion coordinator Agent."""

    decision: GateDecision = Field(
        description="Final release gate verdict: APPROVE, REQUIRE_HUMAN_APPROVAL, or BLOCK."
    )
    risk_score: int = Field(
        ge=0,
        le=100,
        description="Composite release risk score from 0 (safe) to 100 (critical risk).",
    )
    summary: str = Field(
        description="Concise executive summary of the audit findings and gate decision."
    )
    blocking_reasons: list[str] = Field(
        default_factory=list,
        description="Specific issues that block automated release.",
    )
    recommended_actions: list[str] = Field(
        default_factory=list,
        description="Ordered remediation steps before shipping.",
    )
    requires_patch_handoff: bool = Field(
        default=False,
        description="True when a WRITE_SAFE remediation patch handoff is recommended.",
    )


class TraceEvent(BaseModel):
    """Live telemetry event emitted during an OpenMinion audit run."""

    seq: int
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    stage: Literal[
        "runtime_init",
        "tool_call",
        "tool_result",
        "subagent_start",
        "subagent_done",
        "handoff_start",
        "approval_requested",
        "approval_resolved",
        "structured_verdict",
        "session_persisted",
        "error",
        "completed",
    ]
    actor: str
    scope: str | None = None
    message: str
    latency_ms: float | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class ApprovalPrompt(BaseModel):
    """Pending operator approval request triggered by a WRITE_SAFE tool or Handoff."""

    approval_id: str
    run_id: str
    tool_name: str
    scope: str
    reason: str
    args: dict[str, Any] = Field(default_factory=dict)
    status: Literal["pending", "allow_once", "deny"] = "pending"


class AuditRunResult(BaseModel):
    """Complete inspectable artifact produced by one SentinelGate run."""

    run_id: str
    session_id: str
    provider: str
    model: str
    scenario_id: str | None = None
    verdict: ReleaseVerdict
    findings: list[SecurityFinding] = Field(default_factory=list)
    subagent_brief: str | None = None
    remediation_patch: str | None = None
    approval_history: list[ApprovalPrompt] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    total_latency_ms: float = 0.0
    sdk_version: str = "0.1.x"
    openminion_primitives_used: list[str] = Field(default_factory=list)
