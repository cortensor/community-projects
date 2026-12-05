"""Typed output contract the agent must satisfy."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Category = Literal["breaking", "feature", "fix", "docs", "chore"]
CATEGORY_ORDER: tuple[Category, ...] = ("breaking", "feature", "fix", "docs", "chore")
CATEGORY_TITLES = {
    "breaking": "Breaking changes",
    "feature": "Features",
    "fix": "Fixes",
    "docs": "Documentation",
    "chore": "Maintenance",
}


# Small models often answer with Conventional Commit types; map them onto our sections.
CATEGORY_ALIASES = {
    "feat": "feature", "features": "feature", "added": "feature", "add": "feature",
    "bugfix": "fix", "fixes": "fix", "fixed": "fix",
    "doc": "docs", "documentation": "docs",
    "refactor": "chore", "perf": "chore", "test": "chore", "tests": "chore", "ci": "chore",
    "build": "chore", "style": "chore", "maintenance": "chore",
    "break": "breaking", "breaking-change": "breaking", "breaking change": "breaking",
}


class NoteItem(BaseModel):
    category: Category
    text: str = Field(min_length=3)
    commits: list[str] = Field(min_length=1)

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_category(cls, value: object) -> object:
        if isinstance(value, str):
            key = value.strip().lower()
            return CATEGORY_ALIASES.get(key, key)
        return value


class ReleaseNotes(BaseModel):
    version: str
    summary: str
    items: list[NoteItem]


JSON_SHAPE = (
    '{"version": "<version>", "summary": "<one sentence>", "items": '
    '[{"category": "breaking|feature|fix|docs|chore", "text": "<user-facing change>", '
    '"commits": ["<7-char sha>"]}]}'
)
