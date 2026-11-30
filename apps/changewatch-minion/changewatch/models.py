"""Pydantic models for ChangeWatch.

The deterministic layer produces :class:`ChangeFacts`; every model-backed
stage returns a validated model so a malformed model answer surfaces as an
``AgentOutputValidationError`` instead of silently corrupting the report.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["low", "medium", "high", "critical"]


class FileChange(BaseModel):
    """One file touched by the change range."""

    path: str
    status: str  # A, M, D, R, C, T or U from git name-status
    additions: int = 0
    deletions: int = 0
    is_test: bool = False


class CommitInfo(BaseModel):
    sha: str
    author: str
    subject: str


class ChangeFacts(BaseModel):
    """Everything the deterministic git tools collected for a range."""

    repo: str
    repo_name: str
    range: str
    base: str
    head: str
    commits: list[CommitInfo] = Field(default_factory=list)
    files: list[FileChange] = Field(default_factory=list)

    @property
    def total_additions(self) -> int:
        return sum(f.additions for f in self.files)

    @property
    def total_deletions(self) -> int:
        return sum(f.deletions for f in self.files)


class FileCluster(BaseModel):
    """A deterministic grouping of changed files (by directory prefix)."""

    name: str
    files: list[str] = Field(default_factory=list)
    diff: str = ""  # unified diff for the cluster, size-capped


class FileClusterReview(BaseModel):
    """Structured risk review returned by one reviewer subagent."""

    cluster: str
    summary: str
    risk_level: RiskLevel
    behavior_changes: list[str] = Field(default_factory=list)
    tests_touched: list[str] = Field(default_factory=list)
    tests_missing: list[str] = Field(default_factory=list)
    notable_files: list[str] = Field(default_factory=list)


class ReportIntro(BaseModel):
    """The small structured piece the coordinator composes itself.

    The full report is assembled deterministically from this intro plus the
    already-validated cluster reviews, so a small local model never has to
    copy large structured payloads through its output.
    """

    headline: str
    overall_risk: RiskLevel
    delta_since_last_run: str = ""  # empty on the first run for a repo
    recommendations: list[str] = Field(default_factory=list)


class ChangeWatchReport(BaseModel):
    """The coordinator's composed report, before gated publication."""

    repo_name: str
    range: str
    headline: str
    overall_risk: RiskLevel
    delta_since_last_run: str = ""  # empty on the first run for a repo
    cluster_reviews: list[FileClusterReview] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
