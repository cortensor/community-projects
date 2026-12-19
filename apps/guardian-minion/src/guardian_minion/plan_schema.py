"""Typed plan schema for Guardian Minion.

The model proposes a plan as a Pydantic object, not free text: the
OpenMinion SDK validates the reply against this schema (``output_type``)
and raises ``AgentOutputValidationError`` when it does not fit. The loop
falls back to the deterministic rule planner on any validation failure,
so a bad proposal can never reach execution.

A plan is a list of steps; each step names one allowed tool with its
args. Only these tools may appear in a plan: check_calendar, book_slot,
draft_reply, send_reply. ``file_follow_up`` is loop-side, never a plan
step.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ALLOWED_TOOLS = {"check_calendar", "book_slot", "draft_reply", "send_reply"}

REPLY_KINDS = {"confirm", "ask_another_time", "ack", "clarify"}


class PlanStep(BaseModel):
    """One step of a proposed plan."""

    tool: Literal["check_calendar", "book_slot", "draft_reply", "send_reply"]
    args: dict[str, Any] = Field(default_factory=dict)


class Plan(BaseModel):
    """A proposed plan: an ordered list of tool steps."""

    steps: list[PlanStep] = Field(default_factory=list)

    def as_dicts(self) -> list[dict]:
        """Steps as plain dicts, the shape the validator consumes."""
        return [{"tool": s.tool, "args": dict(s.args)} for s in self.steps]
