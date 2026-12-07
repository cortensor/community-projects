"""Pydantic models for OpenMinion structured release audit outputs and deterministic gate verdicts."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class AuditVerdict(str, Enum):
    """LLM proposal verdict before deterministic verification."""

    PASS = "PASS"
    FAIL = "FAIL"


class VerificationStatus(str, Enum):
    """Final neuro-symbolic gate decision after AST/file verification."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AuditClaim(BaseModel):
    """One atomic verifiable claim emitted by the OpenMinion Agent."""

    claim_id: str = Field(..., min_length=1, description="Stable identifier such as C1")
    claim_type: Literal["symbol", "file", "cli_flag", "line_range"] = Field(
        ..., description="Category of repository artifact being asserted"
    )
    file_path: str = Field(..., min_length=1, description="Repository-relative POSIX path")
    symbol_name: str | None = Field(
        default=None, description="Python class/function/method name for claim_type=symbol"
    )
    cli_flag: str | None = Field(
        default=None, description="CLI flag such as --dry-run for claim_type=cli_flag"
    )
    start_line: int | None = Field(default=None, ge=1, description="1-based inclusive start line")
    end_line: int | None = Field(default=None, ge=1, description="1-based inclusive end line")
    statement: str = Field(..., min_length=1, description="Human-readable claim summary")


class AuditReport(BaseModel):
    """Structured report coerced from Agent(output_type=AuditReport)."""

    target_repo: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1)
    proposed_verdict: AuditVerdict
    claims: list[AuditClaim] = Field(default_factory=list)
    release_tag: str | None = None


class GateFailure(BaseModel):
    """Single deterministic check failure blocking release approval."""

    claim_id: str
    code: Literal[
        "PATH_ESCAPE",
        "MISSING_FILE",
        "INVALID_LINE_RANGE",
        "MISSING_SYMBOL",
        "MISSING_CLI_FLAG",
        "EMPTY_CLAIMS",
        "APPROVAL_DENIED",
        "AGENT_PROPOSED_FAIL",
        "SECRET_PATTERN_FOUND",
    ]
    detail: str


class GateResult(BaseModel):
    """Final combined OpenMinion + deterministic verification ledger entry."""

    status: VerificationStatus
    run_id: str | None = None
    session_id: str | None = None
    provider: str
    model: str
    approval_events: list[dict[str, object]] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)
    failures: list[GateFailure] = Field(default_factory=list)
    verified_claims: int = 0
    total_claims: int = 0
    report: AuditReport
    seal_token: str | None = None
