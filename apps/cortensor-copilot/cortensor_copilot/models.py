"""Pydantic v2 structured output contracts for Cortensor Readiness Copilot."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class AuditFinding(BaseModel):
    id: str = Field(..., description="Short diagnostic code, e.g. CORTENSOR-URL-001")
    severity: Literal["critical", "high", "medium", "low"]
    category: Literal["config", "endpoint", "logs", "sdk_compat", "security"]
    summary: str
    evidence: str
    recommended_fix: str

    @field_validator("severity", "category", mode="before")
    @classmethod
    def _lower_enum(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v


class ConfigPatch(BaseModel):
    target_path: str = Field(..., description="Dot-path in agents.json")
    current_value: str
    proposed_value: str
    rationale: str

    @field_validator("current_value", "proposed_value", mode="before")
    @classmethod
    def _coerce_str(cls, v: Any) -> str:
        return "" if v is None else str(v)


class ReadinessAuditReport(BaseModel):
    status: Literal["ready", "degraded", "blocked"]
    provider_mode: str
    endpoint_reachable: bool
    findings: list[AuditFinding] = Field(default_factory=list)
    recommended_patches: list[ConfigPatch] = Field(default_factory=list)
    verification_commands: list[str] = Field(default_factory=list)
    executive_summary: str


class RemediationPlan(BaseModel):
    priority_order: list[str] = Field(default_factory=list)
    safe_auto_patch: dict[str, object] = Field(default_factory=dict)
    operator_notes: str
    requires_approval: bool = True
