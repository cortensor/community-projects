"""Pydantic models for structured audit output and SDK diagnostics."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


Severity = Literal["critical", "high", "medium", "low", "info"]
Verdict = Literal["PASS", "NEEDS_CHANGES", "BLOCK"]


class AuditFinding(BaseModel):
    """One concrete finding discovered in the target repository."""

    category: Literal["security", "sdk_compliance", "reproducibility", "tests", "docs"]
    severity: Severity
    file_path: str
    summary: str
    recommendation: str

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_category(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        norm = value.strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "compliance": "sdk_compliance",
            "sdk": "sdk_compliance",
            "documentation": "docs",
            "test": "tests",
            "testing": "tests",
        }
        return aliases.get(norm, norm)

    @field_validator("severity", mode="before")
    @classmethod
    def _normalize_severity(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class SubagentVerification(BaseModel):
    """Independent verification verdict returned by the read-only verifier subagent."""

    verified: bool
    checked_claims: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    notes: str = ""


class AuditReport(BaseModel):
    """Structured release-readiness verdict validated by OpenMinion output_type."""

    repo_name: str
    verdict: Verdict
    summary: str
    findings: list[AuditFinding] = Field(default_factory=list)
    checks_passed: list[str] = Field(default_factory=list)
    checks_failed: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)


class DiagnosticsRecord(BaseModel):
    """Captured OpenMinion 0.1 runtime, session, approval, and telemetry facts."""

    session_id: str
    trace_id: str | None = None
    run_id: str | None = None
    thread_id: str | None = None
    resumed_from_thread_id: str | None = None
    model_provider: str | None = None
    approval_events: list[dict[str, str]] = Field(default_factory=list)
    stream_chunk_counts: dict[str, int] = Field(default_factory=dict)
    tool_calls: list[dict[str, object]] = Field(default_factory=list)
    telemetry: dict[str, int] = Field(default_factory=dict)
    errors: list[dict[str, object]] = Field(default_factory=list)
    runtime_posture_summary: dict[str, object] = Field(default_factory=dict)
    subagent_verification: SubagentVerification | None = None
