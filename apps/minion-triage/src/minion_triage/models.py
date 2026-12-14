"""Pydantic v2 contracts for MinionTriage inputs, agent outputs, and telemetry."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


SeverityLevel = Literal["P0-Critical", "P1-High", "P2-Medium", "P3-Low"]
TestFramework = Literal["pytest", "vitest"]


class IssuePayload(BaseModel):
    """Normalized representation of a GitHub issue or local bug report fixture."""

    source: str = Field(description="Origin of the issue: 'github-api' or 'local-fixture'")
    repo: str = Field(description="Repository slug (owner/name)")
    number: int = Field(description="Issue number")
    title: str = Field(description="Issue title")
    body: str = Field(default="", description="Full issue markdown body")
    author: str = Field(default="unknown", description="Issue reporter")
    state: str = Field(default="open", description="Issue state")
    labels: list[str] = Field(default_factory=list, description="Attached labels")
    url: str = Field(default="", description="Canonical issue URL")
    candidate_files: list[str] = Field(
        default_factory=list,
        description="File paths extracted heuristically from the issue body/title",
    )
    candidate_symbols: list[str] = Field(
        default_factory=list,
        description="Function, class, or method names extracted from the issue body",
    )


class FileVerification(BaseModel):
    """Verification outcome for one file path referenced in an issue."""

    path: str = Field(description="Relative path referenced by the issue")
    exists: bool = Field(description="Whether the file exists in the target repository")
    line_count: int = Field(default=0, description="Number of lines if file exists")
    matched_symbols: list[str] = Field(
        default_factory=list,
        description="Symbols found in the file with line numbers",
    )
    status: Literal["verified", "stale_or_missing", "outside_workspace"] = Field(
        description="Verification verdict"
    )
    notes: str = Field(default="", description="Short factual observation")


class TriageClassification(BaseModel):
    """Structured output contract for the primary Triage Agent."""

    severity: SeverityLevel = Field(description="Assigned severity tier")
    priority_rationale: str = Field(description="Why this severity tier was assigned")
    root_cause_area: str = Field(description="Component / subsystem owning the defect")
    suspected_root_cause: str = Field(
        description="Concise technical root-cause diagnosis grounded in verified code"
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score in [0, 1]")
    verified_files: list[FileVerification] = Field(
        default_factory=list,
        description="Files checked against the target repository",
    )
    recommended_labels: list[str] = Field(
        default_factory=list,
        description="Recommended GitHub triage labels",
    )


class ReproPlan(BaseModel):
    """Structured output contract for the bounded Reproduction & Stub Subagent."""

    environment_prerequisites: list[str] = Field(
        default_factory=list,
        description="Minimal setup prerequisites needed to reproduce",
    )
    reproduction_steps: list[str] = Field(
        default_factory=list,
        description="Deterministic step-by-step reproduction checklist",
    )
    expected_behavior: str = Field(description="Expected post-fix behavior")
    actual_behavior: str = Field(description="Observed buggy behavior")
    test_framework: TestFramework = Field(description="Target minimal test runner")
    suggested_test_path: str = Field(
        description="Recommended relative path for the minimal reproduction test stub"
    )
    test_stub_code: str = Field(
        description="Self-contained minimal pytest or vitest reproduction stub"
    )


class StageTelemetry(BaseModel):
    """Per-stage OpenMinion execution telemetry."""

    stage: str
    openminion_primitive: str
    session_id: str | None = None
    thread_id: str | None = None
    run_id: str | None = None
    run_state: str | None = None
    duration_ms: int = 0
    stream_events: int = 0
    stats: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApprovalRecord(BaseModel):
    """Audit trail entry recorded when OpenMinion triggers an approval callback."""

    tool_name: str
    approval_id: str
    decision: Literal["allow_once", "deny"]
    args_keys: list[str] = Field(default_factory=list)


class TelemetryEnvelope(BaseModel):
    """Full structured JSON execution telemetry for one MinionTriage run."""

    openminion_version: str
    minion_triage_version: str
    provider: str
    agent_profile: str
    model: str
    repo_root: str
    issue_ref: str
    total_duration_ms: int
    building_blocks_exercised: list[str] = Field(default_factory=list)
    tool_invocations: list[dict[str, Any]] = Field(default_factory=list)
    approvals: list[ApprovalRecord] = Field(default_factory=list)
    stages: list[StageTelemetry] = Field(default_factory=list)
    runtime_posture_summary: dict[str, Any] = Field(default_factory=dict)
    stub_written_path: str | None = None


class TriageReport(BaseModel):
    """Complete end-to-end MinionTriage output bundle."""

    issue: IssuePayload
    classification: TriageClassification
    repro_plan: ReproPlan
    executive_summary: str
    stub_write_status: str
    stub_written_path: str | None = None
    telemetry: TelemetryEnvelope
