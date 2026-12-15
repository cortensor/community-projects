"""The rehearsal plan: which skill, which practice requests, what counts as passing."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator


class Case(BaseModel):
    id: str
    request: str
    expect: Literal["use", "skip"]
    note: str = ""

    @field_validator("id")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c in v for c in "/\\ "):
            raise ValueError(f"case id must be a non-empty slug without spaces or slashes: {v!r}")
        return v


class Thresholds(BaseModel):
    trigger_accuracy: float = Field(0.8, ge=0, le=1)
    checks_pass_rate: float = Field(0.75, ge=0, le=1)


class Plan(BaseModel):
    skill: str
    neighbors: list[str] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    cases: list[Case]
    thresholds: Thresholds = Field(default_factory=Thresholds)

    @field_validator("cases")
    @classmethod
    def _unique(cls, v: list[Case]) -> list[Case]:
        ids = [c.id for c in v]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate case ids: {sorted(dupes)}")
        if not v:
            raise ValueError("a rehearsal needs at least one case")
        return v


def load_plan(path: str | Path) -> tuple[Plan, Path]:
    """Load a plan; returns the plan and the folder that its relative paths resolve against."""
    p = Path(path)
    if p.is_dir():
        p = p / "rehearsal.yaml"
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return Plan.model_validate(data), p.parent


HEADER = """# Rehearsal plan. Paths are relative to this file.
# expect: use  -> the agent should pick the skill for this request
# expect: skip -> it should not (near misses on nearby topics make the best skip cases)
# neighbors: similar-topic skills loaded next to this one, so the picker has a real choice
# checks: leave out to use the skill's own "# Checks" section
"""


def dump_plan(plan: Plan, path: str | Path) -> None:
    data: dict = {"skill": plan.skill, "neighbors": plan.neighbors}
    if plan.checks:
        data["checks"] = plan.checks
    data["cases"] = [{k: v for k, v in c.model_dump().items() if v != ""} for c in plan.cases]
    data["thresholds"] = plan.thresholds.model_dump()
    body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110)
    Path(path).write_text(HEADER + body, encoding="utf-8")
