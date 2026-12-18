"""Typed answer contract for runbook-router.

The contract is deliberately small and strict. The model is asked for one of
two outcomes only:

* ``answered`` - a procedure taken from the runbooks, every step backed by a
  citation into a named skill version;
* ``insufficient_runbook`` - the runbooks do not cover the question, with the
  missing pieces listed so an operator knows what to write next.

The deterministic validator in :mod:`runbook_router.cite` is the only thing
that decides whether an ``answered`` claim survives; a model cannot talk its
way past a quote that is not in the file.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ANSWER_STATUS = ("answered", "insufficient_runbook")
CONFIDENCE_LEVELS = ("high", "medium", "low")

QUOTE_MAX_CHARS = 240
MAX_STEPS = 8


class Citation(BaseModel):
    """One verbatim quotation from one runbook version."""

    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(min_length=1, description="Runbook skill id, e.g. rb-05-payment-webhook-500")
    skill_version: str = Field(min_length=1, description="Version hash reported by `openminion skill list --json`")
    heading: str = Field(min_length=1, description="Heading the quote is taken from, exactly as written")
    quote: str = Field(min_length=1, description=f"Verbatim text from that heading, at most {QUOTE_MAX_CHARS} characters")

    @field_validator("skill_id", "skill_version", "heading", "quote")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned


class Answer(BaseModel):
    """The single object the model must return for a turn."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["answered", "insufficient_runbook"]
    steps: list[str] = Field(default_factory=list, description="1..8 short steps, each taken from a cited runbook")
    citations: list[Citation] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list, description="Parts of the question the runbooks do not cover")
    confidence: Literal["high", "medium", "low"] = "medium"

    @field_validator("steps", "missing")
    @classmethod
    def _clean_list(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for item in value:
            text = " ".join(str(item or "").split())
            if text:
                out.append(text)
        return out


def answer_schema_for_prompt() -> str:
    """A compact schema description embedded in the agent instructions."""

    return (
        "{\n"
        '  "status": "answered" | "insufficient_runbook",\n'
        '  "steps": ["1..8 short steps, each copied in meaning from a cited runbook"],\n'
        '  "citations": [\n'
        '    {"skill_id": "...", "skill_version": "...", "heading": "...", "quote": "... (verbatim, <= 240 chars)"}\n'
        "  ],\n"
        '  "missing": ["what the runbooks do not cover, when status is insufficient_runbook"],\n'
        '  "confidence": "high" | "medium" | "low"\n'
        "}"
    )
