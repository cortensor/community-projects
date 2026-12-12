"""Typed Pydantic and dataclass contracts for Runbook Sentinel."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GitCommitInfo(BaseModel):
    """Summary of a single Git commit observed in the target repository."""

    model_config = ConfigDict(extra="forbid")

    sha: str
    short_sha: str
    author: str
    date: str
    subject: str


class GitSummary(BaseModel):
    """Deterministic Git repository inspection result."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str
    is_git_repo: bool
    branch: str = ""
    head_sha: str = ""
    dirty_files: list[str] = Field(default_factory=list)
    recent_commits: list[GitCommitInfo] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)


class CIFailureFinding(BaseModel):
    """Structured failure signature extracted from a CI or test log."""

    model_config = ConfigDict(extra="forbid")

    category: str
    severity: Literal["critical", "high", "medium", "low"]
    signature: str
    line_number: int
    file_path: str = ""
    excerpt: str = ""


class SecretLeakWarning(BaseModel):
    """Sanitized secret-pattern warning detected in logs or config files."""

    model_config = ConfigDict(extra="forbid")

    pattern_id: str
    line_number: int
    location: str
    note: str


class RunbookCheckResult(BaseModel):
    """Verification result comparing documented runbook commands against repository files."""

    model_config = ConfigDict(extra="forbid")

    doc_path: str
    commands_checked: int
    missing_paths: list[str] = Field(default_factory=list)
    undocumented_env_vars: list[str] = Field(default_factory=list)
    missing_env_examples: list[str] = Field(default_factory=list)
    drift_warnings: list[str] = Field(default_factory=list)


class ConfigReadinessFinding(BaseModel):
    """Inspection result for an OpenMinion agents.json configuration."""

    model_config = ConfigDict(extra="forbid")

    config_path: str
    exists: bool
    default_agent: str = ""
    provider: str = ""
    model: str = ""
    timeout_seconds: int | None = None
    auth_env_name: str = ""
    auth_env_configured: bool = False
    warnings: list[str] = Field(default_factory=list)


class RemediationAction(BaseModel):
    """Actionable remediation step backed by deterministic tool evidence."""

    model_config = ConfigDict(extra="forbid")

    priority: Literal["P0", "P1", "P2"]
    title: str
    target: str
    rationale: str
    evidence_ref: str


class TriageReport(BaseModel):
    """Structured DevOps triage verdict produced by Runbook Sentinel."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["BLOCK", "WARN", "PASS"]
    summary: str
    root_causes: list[str] = Field(default_factory=list)
    remediations: list[RemediationAction] = Field(default_factory=list)
    verified_by_subagent: bool = False
    grounded: bool = True
    fallback_used: bool = False
