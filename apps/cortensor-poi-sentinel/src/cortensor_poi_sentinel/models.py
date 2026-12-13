"""Pydantic schemas for Proof-of-Inference consensus, hygiene, and agent verdicts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class MinerSample(BaseModel):
    """Single inference response observed from a Cortensor or OpenAI-compatible node."""

    endpoint: str
    model: str
    session_id: str | int | None = None
    latency_ms: float = Field(ge=0.0)
    status_code: int = 200
    output_text: str = ""
    parsed_json: dict[str, Any] | None = None
    schema_valid: bool = False
    error: str | None = None


class ConsensusMetrics(BaseModel):
    """Deterministic PoI agreement and latency summary across miner samples."""

    sample_count: int = Field(ge=0)
    successful_count: int = Field(ge=0)
    agreement_ratio: float = Field(ge=0.0, le=1.0)
    majority_value: str = ""
    median_latency_ms: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    schema_pass_rate: float = Field(ge=0.0, le=1.0)
    drift_detected: bool = False


class ConfigHygieneFinding(BaseModel):
    """Static security or compatibility issue found in OpenMinion/Cortensor config."""

    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    rule_id: str
    file_path: str
    message: str
    remediation: str


class PoIAuditVerdict(BaseModel):
    """Structured final verdict returned by the primary OpenMinion audit agent."""

    verdict: Literal["PASS", "WARN", "FAIL"]
    consensus_score: float = Field(ge=0.0, le=1.0)
    agreement_ratio: float = Field(ge=0.0, le=1.0)
    hygiene_issue_count: int = Field(ge=0)
    verified_claims: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    summary: str
    recommended_actions: list[str] = Field(default_factory=list)


class CriticReview(BaseModel):
    """Independent read-only subagent grounding review against recorded evidence."""

    grounded: bool
    unverified_claims: list[str] = Field(default_factory=list)
    notes: str
