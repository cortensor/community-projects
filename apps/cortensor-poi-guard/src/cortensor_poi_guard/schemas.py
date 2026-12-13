"""Typed Pydantic v2 schemas for Cortensor PoI Guard and OpenMinion Agent output."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


ScenarioId = Literal[
    "healthy_quorum",
    "byzantine_drift",
    "urn_retry_recovery",
    "session_failover",
    "latency_degradation",
]


class NodeInferenceSample(BaseModel):
    """Single inference sample returned by a Cortensor session / miner node."""

    session_id: int = Field(..., description="Cortensor session identifier")
    miner_id: str = Field(..., description="Miner or node identifier reported by router")
    model: str = Field(..., description="Resolved model identifier")
    api_mode: str = Field(
        default="cortensor_completion",
        description="OpenMinion CortensorProvider API mode used for this probe",
    )
    output_text: str = Field(default="", description="Normalized completion text")
    latency_ms: int = Field(default=0, ge=0, description="End-to-end call latency in ms")
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    attempts: int = Field(default=1, ge=1)
    urn_present: bool = Field(
        default=False,
        description="Whether Cortensor off-chain URN resolution telemetry was observed",
    )
    failover_used: bool = Field(
        default=False,
        description="Whether CortensorProvider failed over across session pool candidates",
    )
    status: Literal["ok", "error", "empty"] = Field(default="ok")
    error_code: str | None = Field(default=None)
    error_message: str | None = Field(default=None)
    telemetry: dict[str, Any] = Field(default_factory=dict)


class PairwiseSimilarity(BaseModel):
    """Pairwise semantic similarity score between two Cortensor session responses."""

    session_a: int
    session_b: int
    miner_a: str
    miner_b: str
    lexical_jaccard: float = Field(..., ge=0.0, le=1.0)
    bigram_cosine: float = Field(..., ge=0.0, le=1.0)
    structural_agreement: float = Field(..., ge=0.0, le=1.0)
    combined_score: float = Field(..., ge=0.0, le=1.0)


class TelemetrySummary(BaseModel):
    """Aggregated latency, retry, token, and cost telemetry across probed nodes."""

    total_nodes: int
    successful_nodes: int
    failed_nodes: int
    latency_p50_ms: float
    latency_p95_ms: float
    latency_mean_ms: float
    total_input_tokens: int
    total_output_tokens: int
    total_estimated_cost_usd: float
    total_attempts: int
    urn_recoveries: int
    failover_events: int


class ConsensusReport(BaseModel):
    """Proof-of-Inference (PoI) multi-node consensus scoring report."""

    prompt_digest: str
    consensus_score: float = Field(..., ge=0.0, le=1.0)
    min_pair_score: float = Field(..., ge=0.0, le=1.0)
    quorum_threshold: float = Field(..., ge=0.0, le=1.0)
    quorum_passed: bool
    canonical_session_id: int | None = None
    canonical_miner_id: str | None = None
    canonical_answer: str = ""
    outlier_sessions: list[int] = Field(default_factory=list)
    outlier_miners: list[str] = Field(default_factory=list)
    node_scores: dict[str, float] = Field(default_factory=dict)
    pairwise_matrix: list[PairwiseSimilarity] = Field(default_factory=list)
    telemetry: TelemetrySummary
    samples: list[NodeInferenceSample] = Field(default_factory=list)


class ForensicFinding(BaseModel):
    """Structured output returned by the delegated OpenMinion ForensicSubagent."""

    severity: Literal["low", "medium", "high", "critical"] = "low"
    root_cause: str
    suspected_miners: list[str] = Field(default_factory=list)
    recommended_action: str
    evidence_summary: str


class ApprovalAuditEvent(BaseModel):
    """Captured OpenMinion action_policy approval_callback decision."""

    approval_id: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    approved: bool
    reason: str
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class ReleaseGuardVerdict(BaseModel):
    """Typed Pydantic output_type enforced by the OpenMinion Orchestrator Agent."""

    release_id: str
    decision: Literal["APPROVE_RELEASE", "BLOCK_RELEASE", "HOLD_FOR_REVIEW"]
    consensus_score: float = Field(..., ge=0.0, le=1.0)
    quorum_passed: bool
    outlier_miners: list[str] = Field(default_factory=list)
    release_promoted: bool = False
    forensic_handoff_executed: bool = False
    memory_recorded: bool = False
    summary: str
    recommended_next_steps: list[str] = Field(default_factory=list)


class ScenarioDefinition(BaseModel):
    """Descriptor for built-in reproducible Cortensor verification scenarios."""

    id: ScenarioId
    title: str
    description: str
    default_prompt: str
    default_release_id: str
    session_ids: list[int]
    expected_decision: Literal["APPROVE_RELEASE", "BLOCK_RELEASE", "HOLD_FOR_REVIEW"]
    highlights: list[str] = Field(default_factory=list)


class VerificationRunRecord(BaseModel):
    """Complete auditable artifact for one OpenMinion PoI Guard run."""

    run_uuid: str
    created_at_utc: str
    mode: Literal["demo", "live"]
    scenario: str
    provider: str
    model: str
    release_id: str
    prompt: str
    verdict: ReleaseGuardVerdict
    consensus: ConsensusReport | None = None
    forensic_finding: ForensicFinding | None = None
    approval_events: list[ApprovalAuditEvent] = Field(default_factory=list)
    openminion_run_id: str | None = None
    openminion_run_state: str | None = None
    openminion_session_id: str | None = None
    openminion_thread_id: str | None = None
    openminion_stats: dict[str, Any] = Field(default_factory=dict)
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    memory_record_id: str | None = None
    duration_ms: int = 0
