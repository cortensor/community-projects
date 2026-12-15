"""Pydantic contracts for MinionQA outputs and diagnostics."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class QAFinding(BaseModel):
    severity: Literal["critical", "warning", "info"]
    category: str
    message: str
    evidence: str = ""
    remediation: str = ""


class QAReport(BaseModel):
    target: str
    verdict: Literal["SHIP", "HOLD", "FAIL"]
    score: int = Field(ge=0, le=100)
    summary: str
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    passed_checks: list[str] = Field(default_factory=list)
    regression_delta: str = "no_prior_run"
    next_actions: list[str] = Field(default_factory=list)


class ProviderProbeResult(BaseModel):
    agent_id: str
    provider: str
    model: str
    base_url: str
    api_key_env: str
    api_key_present: bool
    reachable: bool
    http_status: int | None = None
    latency_ms: int | None = None
    detail: str = ""
