"""Pydantic output contracts for MinionCheck structured agent runs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Finding(BaseModel):
    """Single actionable finding from a repository readiness audit."""

    category: Literal["structure", "security", "checklist", "tests"]
    severity: Literal["pass", "info", "warning", "blocker"]
    message: str
    recommendation: str = ""


class TriageReport(BaseModel):
    """Structured readiness report returned by the OpenMinion Agent."""

    repo_name: str
    overall_status: Literal["READY", "NEEDS_FIXES", "BLOCKED"]
    readiness_score: int = Field(ge=0, le=100)
    findings: list[Finding]
    recommended_actions: list[str] = Field(default_factory=list)
    summary: str = ""
