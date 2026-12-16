"""Pydantic data models for MinionProbe diagnostics, regression runs, and safe patches."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, StrictBool


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


Severity = Literal["info", "warning", "error"]


class ConfigFinding(BaseModel):
    """Single finding from inspecting an OpenMinion project configuration."""

    code: str
    severity: Severity
    message: str
    field_path: str = ""
    recommendation: str = ""


class DatabaseHealth(BaseModel):
    """Read-only health summary of one SQLite database in an OpenMinion data root."""

    name: str
    path: str
    size_bytes: int
    skipped: bool = False
    integrity_ok: bool
    integrity_detail: str = "ok"
    journal_mode: str = ""
    tables: dict[str, int] = Field(default_factory=dict)
    error: str | None = None


class TraceSummary(BaseModel):
    """Summary of JSONL trace or log files discovered in a target project."""

    files_found: int = 0
    files_checked: int = 0
    files_skipped: int = 0
    read_errors: int = 0
    total_events: int = 0
    malformed_lines: int = 0
    error_events: int = 0
    sample_files: list[str] = Field(default_factory=list)


class EnvironmentInfo(BaseModel):
    """Runtime environment details for OpenMinion compatibility auditing."""

    python_version: str
    python_major_minor: str
    openminion_version: str
    platform: str
    notes: list[str] = Field(default_factory=list)


class ProjectDiagnosticReport(BaseModel):
    """Complete read-only diagnostic report for a target OpenMinion project."""

    target_root: str
    generated_at: str = Field(default_factory=utc_now_iso)
    config_path: str | None = None
    config_sha256: str | None = None
    config_valid: bool = False
    active_provider: str = ""
    action_policy_mode: str = ""
    environment: EnvironmentInfo
    findings: list[ConfigFinding] = Field(default_factory=list)
    databases: list[DatabaseHealth] = Field(default_factory=list)
    traces: TraceSummary = Field(default_factory=TraceSummary)
    overall_status: Literal["healthy", "degraded", "broken"] = "healthy"
    suggested_patches: list[dict[str, Any]] = Field(default_factory=list)


class AgentDiagnosisOutput(BaseModel):
    """Structured Pydantic output coerced by OpenMinion Agent(output_type=...)."""

    status: Literal["healthy", "degraded", "broken"]
    summary: str
    top_issues: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)


class SuiteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegressionExpectation(SuiteInput):
    """Assertions checked against an OpenMinion turn result."""

    contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)
    expect_error: bool = False
    expect_error_contains: str | None = None
    require_run_id: bool = True
    require_session_id: bool = True
    require_tool_called: list[str] = Field(default_factory=list)
    require_approval_called: bool | None = None
    require_write_occurred: bool | None = None


class RegressionStep(SuiteInput):
    """Single prompt turn inside a regression scenario."""

    prompt: str = Field(min_length=1)
    resume: bool = False
    timeout_seconds: float | None = None
    approve_writes: StrictBool = False
    scratch_file: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]+\.py$")
    expect: RegressionExpectation = Field(default_factory=RegressionExpectation)


class RegressionCase(SuiteInput):
    """Named scenario executed against an OpenMinion Agent runtime."""

    id: str
    title: str
    category: Literal[
        "tool_calling",
        "edge_case",
        "session_resume",
        "approval_gate",
        "error_handling",
        "structured_output",
    ]
    description: str = ""
    session_id: str | None = None
    use_structured_output: bool = False
    steps: list[RegressionStep] = Field(min_length=1)


class RegressionSuite(SuiteInput):
    """YAML-defined OpenMinion regression test suite."""

    name: str
    description: str = ""
    target_project: str | None = None
    cases: list[RegressionCase] = Field(min_length=1)


class RegressionStepResult(BaseModel):
    """Observed outcome for one turn inside a regression case."""

    step_index: int
    prompt: str
    passed: bool
    duration_ms: float
    run_id: str | None = None
    session_id: str | None = None
    thread_id: str | None = None
    run_state: str | None = None
    reply_preview: str = ""
    error_type: str | None = None
    error_message: str | None = None
    tools_invoked: list[str] = Field(default_factory=list)
    approvals_requested: list[dict[str, Any]] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)


class RegressionCaseResult(BaseModel):
    """Aggregated outcome for one regression case."""

    id: str
    title: str
    category: str
    passed: bool
    duration_ms: float
    steps: list[RegressionStepResult] = Field(default_factory=list)


class RegressionReport(BaseModel):
    """Full structured output of a MinionProbe regression suite execution."""

    suite_name: str
    generated_at: str = Field(default_factory=utc_now_iso)
    provider: str
    model: str
    openminion_version: str
    python_version: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    total_duration_ms: float
    trace_path: str | None = None
    cases: list[RegressionCaseResult] = Field(default_factory=list)


class PatchProposal(BaseModel):
    """A proposed WRITE_SAFE change requiring human approval before execution."""

    proposal_id: str
    _used: bool = PrivateAttr(default=False)
    original_sha256: str
    target_root: str
    target_path: str
    summary: str
    patch_updates: dict[str, Any] = Field(default_factory=dict)
    key_envs: list[str] = Field(default_factory=list)
    before_status: str = ""
    before_findings: int = 0


class PatchExecutionResult(BaseModel):
    """Result of executing a WRITE_SAFE patch tool through OpenMinion ActionPolicy."""

    proposal_id: str
    tool_name: str
    target_path: str
    approval_requested: bool
    approved: bool
    applied: bool
    before_hash: str
    after_hash: str
    backup_path: str | None = None
    recheck: str | None = None
    verified: bool = False
    changes: list[str] = Field(default_factory=list)
    field_diffs: list[dict[str, str]] = Field(default_factory=list)
    before_status: str | None = None
    before_findings: int | None = None
    after_findings: int | None = None
    run_id: str | None = None
    session_id: str | None = None
    note: str = ""


class TraceEvent(BaseModel):
    """Single JSONL trace record emitted during MinionProbe execution."""

    timestamp: str = Field(default_factory=utc_now_iso)
    event_type: str
    case_id: str | None = None
    step_index: int | None = None
    session_id: str | None = None
    run_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
