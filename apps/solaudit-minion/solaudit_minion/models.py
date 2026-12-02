"""Typed Pydantic v2 contracts for SolAuditMinion."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
RiskRating = Literal["BLOCK_DEPLOY", "REVIEW_REQUIRED", "LOW_RISK"]


class StaticSignal(BaseModel):
    """Deterministic static detector hit grounded to an exact source line."""

    rule_id: str
    severity: Severity
    category: str
    function_name: str
    line_number: int = Field(ge=1)
    snippet: str
    explanation: str


class ContractSnapshot(BaseModel):
    """Deterministic structural summary of a Solidity source file."""

    contract_name: str
    file_path: str
    sha256: str
    line_count: int = Field(ge=1)
    pragma: str = ""
    functions: list[str] = Field(default_factory=list)
    modifiers: list[str] = Field(default_factory=list)
    state_variables: list[str] = Field(default_factory=list)
    signals: list[StaticSignal] = Field(default_factory=list)


class SecurityFinding(BaseModel):
    """Structured security finding returned by the specialist OpenMinion subagent."""

    finding_id: str
    rule_id: str = ""
    title: str
    severity: Severity
    function_name: str
    line_number: int = Field(ge=1)
    summary: str
    exploit_scenario: str
    recommendation: str
    invariant_assertion: str


class AuditVerdict(BaseModel):
    """Pydantic-validated output contract enforced on OpenMinion subagent turns."""

    contract_name: str
    risk_rating: RiskRating
    executive_summary: str
    findings: list[SecurityFinding] = Field(default_factory=list)
    invariants: list[str] = Field(default_factory=list)


class GroundingCheck(BaseModel):
    """Result of deterministic verification against real Solidity source."""

    passed: bool
    verified_findings: int = 0
    rejected_findings: list[str] = Field(default_factory=list)
    missed_static_rules: list[str] = Field(default_factory=list)


class RemediationDelta(BaseModel):
    """Deterministic cross-run remediation comparison against prior MemoryBundle baseline."""

    previous_run_sha256: str | None = None
    fixed_rules: list[str] = Field(default_factory=list)
    persisting_rules: list[str] = Field(default_factory=list)
    new_rules: list[str] = Field(default_factory=list)
    summary: str = "Initial baseline run (no prior audit memory)."


class ApprovalDecisionRecord(BaseModel):
    """Audit record for every invocation intercepted by the OpenMinion approval_callback."""

    approval_id: str
    tool_name: str
    decision: Literal["ALLOW_ONCE", "DENY"]
    reason: str
    args_keys: list[str] = Field(default_factory=list)


class RunReceipt(BaseModel):
    """Reproducible, verifiable execution receipt for one SolAuditMinion run."""

    version: str = "0.1.0"
    openminion_version: str
    provider: str
    model: str
    mode: Literal["live", "offline-local-http"]
    session_id: str
    contract_path: str
    contract_sha256: str
    verdict: AuditVerdict
    grounding: GroundingCheck
    remediation_delta: RemediationDelta
    approvals: list[ApprovalDecisionRecord] = Field(default_factory=list)
    stream_chunk_count: int = 0
    stream_chunk_kinds: list[str] = Field(default_factory=list)
    report_path: str | None = None
    invariant_test_path: str | None = None
    memory_bundle_path: str | None = None
    coordinator_run_state: str | None = None
    specialist_run_state: str | None = None
    publisher_deny_verified: bool = False
    publisher_allow_verified: bool = False
    publisher_replay_blocked: bool = False
    destructive_patch_blocked: bool = False
    elapsed_ms: int = 0
    errors: list[str] = Field(default_factory=list)
