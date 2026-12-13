"""Typed Pydantic models for structured OpenMinion agent outputs and audit artifacts."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class EndpointProbeResult(BaseModel):
    url: str
    kind: Literal["http", "mcp", "cortensor_router"]
    reachable: bool
    status_code: int | None = None
    latency_ms: int = 0
    https: bool = False
    x402_detected: bool = False
    mcp_tool_count: int | None = None
    verdict: Literal["HEALTHY", "DEGRADED", "CRITICAL"] = "HEALTHY"
    notes: str = ""


class RemediationItem(BaseModel):
    priority: Literal["P0", "P1", "P2"]
    target: str
    action: str
    rationale: str


class AuditReport(BaseModel):
    summary: str = Field(description="Executive one-paragraph health summary of all audited targets.")
    overall_status: Literal["HEALTHY", "DEGRADED", "CRITICAL"]
    targets_checked: int = 0
    findings: list[str] = Field(default_factory=list)
    remediations: list[RemediationItem] = Field(default_factory=list)
    quarantine_recommended: bool = False
