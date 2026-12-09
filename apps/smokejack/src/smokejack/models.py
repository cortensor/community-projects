"""Shared data shapes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Diagnosis(BaseModel):
    summary: str
    suspected_root_cause: str
    file_refs: list[str] = Field(default_factory=list)
    is_known_upstream: bool = False
    upstream_refs: list[str] = Field(default_factory=list)
    confidence: Literal["low", "med", "high"] = "low"
    suggested_fix: str = ""

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalise_confidence(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            if v in ("medium", "moderate", "mid"):
                return "med"
        return v

    @field_validator("file_refs", "upstream_refs", mode="before")
    @classmethod
    def _listify(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return [str(x) for x in v]


DIAGNOSIS_JSON_SHAPE = """{
  "summary": "<one or two sentences, what is broken>",
  "suspected_root_cause": "<the cause, naming code you actually read>",
  "file_refs": ["relative/path.py:120", "..."],
  "is_known_upstream": false,
  "upstream_refs": ["https://github.com/<owner>/<repo>/issues/123", "..."],
  "confidence": "low" | "med" | "high",
  "suggested_fix": "<what to change>"
}"""
