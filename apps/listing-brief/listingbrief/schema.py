from __future__ import annotations

from pydantic import BaseModel, Field


class ListingBrief(BaseModel):
    """Structured intake brief for one contest or hackathon listing note."""

    title: str
    source_path: str
    official_link: str | None = None
    prize_note: str | None = None
    deadline_note: str | None = None
    deliverables: list[str] = Field(default_factory=list)
    blocker_flags: list[str] = Field(default_factory=list)
    missing_sections: list[str] = Field(default_factory=list)
    no_intake_blockers: bool = False
    summary: str = ""
