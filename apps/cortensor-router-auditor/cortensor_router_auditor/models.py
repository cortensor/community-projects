"""Pydantic models for Cortensor Router & OpenMinion agent auditing."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EndpointProbeResult(BaseModel):
    target_url: str
    reachable: bool
    http_status: int | None = None
    latency_ms: float = 0.0
    api_mode: Literal["cortensor_v2", "cortensor_v1", "openai_compat", "unreachable"] = "unreachable"
    models_detected: list[str] = Field(default_factory=list)
    error: str | None = None


class SchemaAuditMetrics(BaseModel):
    tool_count: int
    total_schema_bytes: int
    estimated_tokens: int
    duplicate_schema_blocks: int
    within_4k_budget: bool
    within_8k_budget: bool
    warnings: list[str] = Field(default_factory=list)


class AuditVerdict(BaseModel):
    target_url: str
    provider_mode: str
    health_status: Literal["healthy", "degraded", "unreachable"]
    readiness_score: int = Field(ge=0, le=100)
    findings: list[str] = Field(default_factory=list)
    recommended_fixes: list[str] = Field(default_factory=list)
    summary: str


class ReviewOpinion(BaseModel):
    approved: bool
    evidence_grounded: bool
    notes: str
