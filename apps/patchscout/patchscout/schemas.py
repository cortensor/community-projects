"""Typed Pydantic v2 output schemas and trace records for PatchScout."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RiskFinding(BaseModel):
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    file_path: str
    category: str
    evidence: str
    recommendation: str


class TriageReport(BaseModel):
    decision: Literal["APPROVE", "CHANGES_REQUESTED", "BLOCK"]
    risk_score: int = Field(ge=0, le=100)
    summary: str
    findings: list[RiskFinding] = Field(default_factory=list)
    required_checks: list[str] = Field(default_factory=list)


class StageTrace(BaseModel):
    stage: str
    building_blocks: list[str]
    status: Literal["ok", "blocked_as_expected", "error"]
    duration_ms: int
    session_id: str | None = None
    run_id: str | None = None
    output_preview: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


class WorkflowArtifact(BaseModel):
    project: str = "PatchScout"
    version: str = "0.1.0"
    openminion_version: str
    provider_label: str
    model_label: str
    target_repo: str
    generated_at: str
    capability_matrix: list[dict[str, Any]] = Field(default_factory=list)
    tool_invocations: list[dict[str, Any]] = Field(default_factory=list)
    triage_report: TriageReport | None = None
    stages: list[StageTrace] = Field(default_factory=list)
    remediation_plan: str = ""
    executive_summary: str = ""
