from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ReviewVerdict(BaseModel):
    """What the reviewer subagent returns."""
    verdict: Literal["accept", "reject"]
    reason: str = Field(description="One or two sentences.")


class FixReport(BaseModel):
    """The agent's own account of the run. The harness checks it against a fresh simulation."""
    status: Literal["fixed", "not_fixed", "patch_declined", "gave_up"]
    root_cause: str = Field(description="One sentence naming the bug in the design.")
    file: str = ""
    summary_of_change: str = ""
    reviewer_verdict: str = ""
