"""Rubric configuration: which mechanical checks run and what counts as acceptable."""
from __future__ import annotations

from pathlib import Path

import yaml
from typing import Literal

from pydantic import BaseModel, model_serializer

from hallmarked.canon import sha256_hex


class CheckConfig(BaseModel):
    min_quote_chars: int = 8
    max_quote_window: int = 200
    require_severity_reason: bool = True
    check_symbols: bool = True
    check_patch: bool = True


class AcceptConfig(BaseModel):
    max_fabricated: int = 0
    min_passed: int = 1
    allow_no_issues: bool = True


class Rubric(BaseModel):
    name: str
    version: int
    # None: code review. "triage": issue triage (hallmarked.triage). Left out of the dump when None,
    # so code-review rubrics (and the job.json that records them) are unchanged.
    kind: Literal["triage"] | None = None
    checks: CheckConfig = CheckConfig()
    accept: AcceptConfig = AcceptConfig()
    judge_questions: list[str] = []

    @model_serializer(mode="wrap")
    def _drop_unset_kind(self, handler):
        data = handler(self)
        if isinstance(data, dict) and data.get("kind") is None:
            data.pop("kind", None)
        return data


def load_rubric(rubric_dir: Path) -> Rubric:
    data = yaml.safe_load((Path(rubric_dir) / "criteria.yaml").read_text(encoding="utf-8"))
    return Rubric.model_validate(data)


def rubric_hash(rubric_dir: Path) -> str:
    rubric_dir = Path(rubric_dir)
    return sha256_hex((rubric_dir / "criteria.yaml").read_bytes() + b"\0"
                      + (rubric_dir / "SKILL.md").read_bytes())
