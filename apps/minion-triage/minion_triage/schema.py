"""Structured triage schemas handed to the model as OpenMinion typed output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["bug", "feature", "docs", "question", "chore"]
Severity = Literal["critical", "high", "medium", "low"]


class IssueTriage(BaseModel):
    number: int = Field(description="GitHub issue number that was triaged")
    kind: Kind = Field(description="One category for the request")
    area: str = Field(description="Short subsystem tag, e.g. api, cli, providers, docs")
    severity: Severity = Field(description="Impact if left unfixed")
    duplicate_of: int | None = Field(
        default=None, description="Issue number this duplicates, or null when unknown"
    )
    needs_info: bool = Field(description="True when the report lacks a reproduction")
    suggested_labels: list[str] = Field(
        default_factory=list, description="Up to three repository labels"
    )
    one_line: str = Field(description="What the issue asks for, at most 120 characters")
    next_action: str = Field(description="The single next step for a maintainer")


class TriageReport(BaseModel):
    summary: str = Field(description="Two sentences: what arrived and where to start")
    top_priority: int = Field(description="Issue number the maintainer should open first")
    issues: list[IssueTriage] = Field(default_factory=list)


class LabelProposal(BaseModel):
    number: int
    labels: list[str]
    reason: str
