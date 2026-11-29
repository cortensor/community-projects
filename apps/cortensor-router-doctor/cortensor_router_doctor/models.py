"""Pydantic schemas for structured OpenMinion diagnostic outputs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DiagnosticFinding(BaseModel):
    """Single audited finding from config, endpoint, or router log inspection."""

    code: str = Field(description="Short machine-readable finding code, e.g. CORTENSOR_INLINE_SECRET")
    severity: Literal["critical", "high", "medium", "low", "info"]
    component: str = Field(description="Component name such as config, router_endpoint, router_logs, or runtime")
    summary: str = Field(description="One-sentence summary of the issue or check result")
    recommendation: str = Field(description="Concrete, actionable fix")


class IncidentReport(BaseModel):
    """Structured triage report returned by the OpenMinion diagnostic agent."""

    overall_status: Literal["healthy", "degraded", "critical"]
    summary: str = Field(description="Concise 1-2 sentence executive summary of node/router health")
    findings: list[DiagnosticFinding] = Field(default_factory=list)
    immediate_actions: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score from 0.0 to 1.0")
