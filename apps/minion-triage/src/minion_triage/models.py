"""Typed triage schema.

The classification step of MinionTriage asks the model for a ``TriageReport``
via OpenMinion's ``output_type`` support, so every field here is validated by
Pydantic before the workflow continues. Free-text model output is never
trusted downstream; only this schema is.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["bug", "feature", "docs", "question", "other"]
Priority = Literal["P0", "P1", "P2", "P3"]


class IssueTriage(BaseModel):
    """One classified issue."""

    number: int
    title: str
    category: Category
    priority: Priority  # P0 blocks users now; P1 important; P2 normal; P3 minor
    summary: str  # one sentence
    suggested_labels: list[str] = Field(default_factory=list)  # up to three
    needs_info: bool = False  # true when too vague for a maintainer to act on
    rationale: str  # why this category and priority


class TriageReport(BaseModel):
    """The full triage result for one repository run."""

    repo: str
    issue_count: int
    items: list[IssueTriage]
    highlights: str
