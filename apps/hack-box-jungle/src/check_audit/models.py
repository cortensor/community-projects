"""The shapes of the data: what a tool found, what was decided about it, and how a question ended."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low"]
# real: it matters in this project. false_alarm: it cannot hurt here.
# needs_human: the AI looked and could not tell. unreviewed: no AI looked at it.
Verdict = Literal["real", "false_alarm", "needs_human", "unreviewed"]
Outcome = Literal["pass", "fail", "review", "not_checked", "not_needed"]
GoalState = Literal["ran", "not_needed", "failed"]


class Finding(BaseModel):
    id: str
    tool: str
    rule: str
    title: str
    file: str
    line: int
    tool_severity: Severity
    goal: str = ""
    evidence: str = ""  # what the tool saw, when that is not a line of code
    fact: bool = False  # measured, not guessed: no AI has to judge it
    fix: str = ""  # advice that came with the tool


class Review(BaseModel):
    """What was decided about one finding."""

    verdict: Verdict
    severity: Severity
    reason: str = Field(max_length=600)
    fix: str = Field(default="", max_length=600)
    reviewed_by: str


class ReviewedFinding(BaseModel):
    finding: Finding
    review: Review
    number: int = 0
    lines: list[int] = []  # every line where the same tool repeats the same rule
    also: list[Finding] = []  # the same problem, told by other tools
    joined: str = ""  # one line with what all of them said, written by the AI


class GoalResult(BaseModel):
    goal: str
    tool: str
    state: GoalState
    found: int = 0
    note: str = ""


class CheckResult(BaseModel):
    check: str
    outcome: Outcome
    summary: str
    items: list[ReviewedFinding] = []
    goals: list[GoalResult] = []
    total_findings: int = 0
    seconds: float = 0.0
    facts: dict[str, int | None] = {}
