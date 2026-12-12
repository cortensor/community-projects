"""Pydantic v2 contracts for MinionAudit scans, verdicts, and SDK probes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class AuditFinding(BaseModel):
    """One deterministic, line-grounded finding from AST or config inspection."""

    rule_id: str = Field(..., description="Rule identifier such as OM001..OM012")
    severity: Severity
    title: str
    file_path: str = Field(..., description="Repository-relative POSIX path")
    line: int = Field(default=1, ge=1)
    evidence: str = Field(..., description="Short excerpt or redacted structural proof")
    recommendation: str
    sdk_reference: str = Field(
        default="",
        description="Optional OpenMinion SDK module or issue reference",
    )


class ScanReport(BaseModel):
    """Aggregate deterministic evidence collected before model reasoning."""

    target: str
    files_scanned: int
    python_files_scanned: int
    config_files_scanned: int
    findings: list[AuditFinding] = Field(default_factory=list)
    severity_counts: dict[str, int] = Field(default_factory=dict)
    readiness_score: int = Field(..., ge=0, le=100)


class RemediationAction(BaseModel):
    """One prioritized, actionable remediation step grounded in a rule ID."""

    priority: int = Field(..., ge=1)
    rule_id: str
    file_path: str
    action: str


class AuditVerdict(BaseModel):
    """Typed structured output validated by OpenMinion Agent(output_type=AuditVerdict)."""

    release_verdict: Literal["PASS", "WARN", "BLOCK"]
    risk_summary: str
    critical_or_high_count: int = Field(..., ge=0)
    top_remediations: list[RemediationAction] = Field(default_factory=list)
    cortensor_readiness_note: str


class VerifierAssessment(BaseModel):
    """Structured output returned by the bounded read-only verifier subagent."""

    confirmed_rule_ids: list[str] = Field(default_factory=list)
    suspected_false_positives: list[str] = Field(default_factory=list)
    verification_note: str


class ProbeCheck(BaseModel):
    """Result of one automated OpenMinion 0.1.x building-block check."""

    check_id: str
    building_block: str
    status: Literal["PASS", "BUG_REPRODUCED", "WARN", "ERROR"]
    detail: str
    reference: str = ""


class ProbeReport(BaseModel):
    """Full OpenMinion SDK compatibility and bug-verification report."""

    openminion_version: str
    python_version: str
    platform: str
    checks: list[ProbeCheck] = Field(default_factory=list)
