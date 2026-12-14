"""Structured review schema (the agent's output contract).

The investigator agent must end its run by calling the ``submit_review``
tool with exactly this shape. The OpenMinion SDK validates the tool
arguments against this pydantic model before the tool runs, so a malformed
verdict can never be written to disk.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Finding(BaseModel):
    """One review finding tied to a file in the diff."""

    file: str = Field(description="Repository-relative path of the file")
    line: int | None = Field(
        default=None, description="Line number in the new file, if known"
    )
    severity: Literal["blocker", "major", "minor", "nit"] = Field(
        description="How bad the finding is",
    )
    category: Literal[
        "correctness", "security", "tests", "docs", "style", "performance"
    ] = Field(description="What kind of finding it is")
    summary: str = Field(description="One-sentence summary of the issue")
    evidence: str = Field(
        description="Short diff excerpt or quote that shows the issue"
    )
    suggestion: str = Field(description="Concrete fix the author can apply")


class ReviewChecks(BaseModel):
    """Yes/no checks the reviewer must answer from the diff."""

    has_tests: bool = Field(description="True if the PR adds or updates tests")
    docs_updated: bool = Field(
        description="True if docs/README change when behaviour changes"
    )
    secrets_risk: bool = Field(
        description="True if the diff may leak a secret, token or credential"
    )
    breaking_change: bool = Field(
        description="True if the change breaks an existing public API or behaviour"
    )
    notes: str = Field(
        default="", description="One line explaining any 'True' that needs context"
    )


class PRReview(BaseModel):
    """The complete structured verdict for one pull request."""

    verdict: Literal["approve", "request-changes", "comment"] = Field(
        description="The overall call for this PR",
    )
    summary: str = Field(
        description="Two or three sentences: what the PR does and the overall call"
    )
    checks: ReviewChecks
    findings: list[Finding] = Field(
        default_factory=list,
        description="Findings ordered worst-first; empty when the PR is clean",
    )
