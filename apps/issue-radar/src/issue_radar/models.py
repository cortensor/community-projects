"""Typed contracts shared by tools, store, and reports."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Category = Literal["bug", "feature", "docs", "question", "chore"]
Severity = Literal["P0", "P1", "P2", "P3"]

CATEGORIES: tuple[str, ...] = ("bug", "feature", "docs", "question", "chore")
SEVERITIES: tuple[str, ...] = ("P0", "P1", "P2", "P3")
AREAS: tuple[str, ...] = (
    "runtime",
    "providers",
    "tools",
    "sessions-memory",
    "config",
    "brain",
    "approvals",
    "security",
    "cli",
    "docs",
    "packaging",
    "ui",
    "other",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class IssueSnapshot(BaseModel):
    """One issue as fetched from GitHub (PRs filtered out)."""

    repo: str
    number: int
    title: str
    body: str = ""
    url: str = ""
    state: str = "open"
    labels: list[str] = Field(default_factory=list)
    comments: int = 0
    author: str = ""
    created_at: str = ""
    updated_at: str = ""
    fetched_at: str = Field(default_factory=utc_now)

    @property
    def key(self) -> tuple[str, int]:
        return (self.repo, self.number)

    @property
    def age_days(self) -> int:
        if not self.created_at:
            return 0
        try:
            created = datetime.fromisoformat(self.created_at.replace("Z", "+00:00"))
        except ValueError:
            return 0
        return max(0, (datetime.now(timezone.utc) - created).days)


class TriageDecision(BaseModel):
    """The model-facing unit of work: one decision per issue."""

    number: int = Field(description="GitHub issue number")
    category: Category = Field(description="bug | feature | docs | question | chore")
    severity: Severity = Field(
        description="P0 data-loss/security, P1 broken core flow, P2 degraded, P3 polish"
    )
    area: str = Field(description="One area from the taxonomy, e.g. runtime, tools")
    duplicate_of: int | None = Field(
        default=None, description="Issue number this duplicates, if any"
    )
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(description="One or two sentences citing evidence")
    suggested_reply: str = Field(
        description="A short, kind maintainer reply the team could post"
    )
    needs_info: bool = Field(
        default=False, description="True when the report lacks reproduction details"
    )
    needs_human: bool = Field(
        default=False, description="True when a maintainer must make the call"
    )
    human_reason: str = Field(
        default="", description="Why a human is needed (only when needs_human)"
    )

    @field_validator("area")
    @classmethod
    def _known_area(cls, value: str) -> str:
        cleaned = value.strip().lower().replace("_", "-")
        return cleaned if cleaned in AREAS else "other"


class SubmitTriageArgs(BaseModel):
    """Arguments for the single model-facing triage tool."""

    decisions: list[TriageDecision] = Field(
        description="One decision per issue in the batch"
    )
    notes: str = Field(
        default="", description="Optional one-sentence note about the batch"
    )


class TriageSummary(BaseModel):
    """Structured final answer for one triage turn."""

    triaged: int = Field(description="How many issues received a decision this turn")
    p0_p1: list[int] = Field(
        default_factory=list, description="Issue numbers classified P0 or P1"
    )
    duplicates: list[int] = Field(
        default_factory=list, description="Issue numbers judged duplicates"
    )
    notes: str = Field(default="", description="Anything the maintainer must know")


class DuplicateVerdict(BaseModel):
    """Typed output of the duplicate-auditor subagent."""

    same_problem: bool
    canonical: int | None = None
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)


class ReleaseNote(BaseModel):
    headline: str
    body: str
    category: Literal["feature", "fix", "docs", "breaking", "chore"]
    pr_number: int | None = None


class ReleaseNotes(BaseModel):
    version: str
    highlights: list[str] = Field(default_factory=list)
    notes: list[ReleaseNote] = Field(default_factory=list)


class SubmitReleaseArgs(ReleaseNotes):
    """Arguments for the release-notes tool (same shape as ReleaseNotes)."""


class StoredDecision(BaseModel):
    repo: str
    number: int
    issue_updated_at: str
    issue_title: str
    decision: TriageDecision
    decided_at: str
    run_id: str
    source: Literal["model", "fallback"] = "model"


class RunRecord(BaseModel):
    run_id: str
    repo: str
    kind: Literal["triage", "release-notes"]
    started_at: str
    finished_at: str = ""
    status: str = "running"
    model: str = ""
    session_id: str = ""
    triaged: int = 0
    skipped: int = 0
    calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0
    error: str = ""
