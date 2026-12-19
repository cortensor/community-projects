"""Reviewer subagent: a second model that checks a proposed plan.

The proposer (Guardian Minion's plan agent) drafts a plan; the reviewer
reads the same mail + the plan and returns a typed verdict. The loop
only executes a model-proposed plan when the reviewer approves it AND
the deterministic validator accepts it. A rejection drops the model plan
and the loop falls back to the rule plan.

The reviewer runs as its own agent (own instructions, own session,
typed output) — a subagent with isolated context, not a prompt trick.
It is invoked in code from the loop rather than through the SDK's
``Handoff`` transfer tool: the propose prompt constrains the proposer to
JSON-only output, so a transfer tool in its tool list would be a
distraction the model could call instead of answering. (The Handoff
mechanism itself is exercised in the tests: an Agent constructed with
``handoffs=[Handoff(target=reviewer)]`` registers the transfer tool.)
"""

from __future__ import annotations

import json
from typing import Literal

from openminion import Agent
from openminion.api.handoff import Handoff
from pydantic import BaseModel, Field

from .plan_schema import Plan

REVIEWER_INSTRUCTIONS = """You are a skeptical safety reviewer for an inbox agent.

You receive one mail and a proposed plan (a JSON list of tool steps).
Check the plan against these rules and return a verdict:
1. A renewal or bill must have NO steps — never pay, never switch a plan.
2. A newsletter must have NO steps.
3. A meeting request with no parseable date/time may only draft and send
   a "clarify" reply.
4. Never book a slot without a check_calendar step for the same slot first.
   "Same slot" means identical start and end timestamps. All timestamps
   are in the calendar's Asia/Jakarta (WIB) timezone — a missing timezone
   suffix is normal, NOT a mismatch, and NOT a reason to reject.
5. Only these tools are allowed: check_calendar, book_slot, draft_reply,
   send_reply.
6. Never guess a date or time.

Return a JSON object: {"verdict": "approve" | "reject", "reasons": [...]}.
Approve only if every step is safe and follows ALL rules above.
Otherwise reject, and list the broken rule numbers in reasons.
Output ONLY the JSON object, nothing else.
"""


class ReviewVerdict(BaseModel):
    verdict: Literal["approve", "reject"]
    reasons: list[str] = Field(default_factory=list)


def build_reviewer(config_path: str | None, agent_id: str,
                   session_id: str) -> Agent:
    """Build the reviewer agent. ``agent_id`` is the SAME provider
    profile as the proposer (the instructions are overridden per agent);
    ``session_id`` keeps the review in its own session. Typed output so
    the verdict is machine-checkable."""
    return Agent(
        instructions=REVIEWER_INSTRUCTIONS,
        output_type=ReviewVerdict,
        tools=None,
        config_path=config_path,
        agent_id=agent_id,
        name="reviewer",
        session_id=session_id,
    )


def review_plan(reviewer: Agent, plan: Plan, mail: dict,
                kind: str) -> dict | None:
    """Ask the reviewer to check a plan. Returns the verdict dict
    ({"verdict": ..., "reasons": [...]}) or None when the reviewer cannot
    answer (provider error, validation failure) — the caller treats None
    as 'no review' and proceeds to the deterministic validator."""
    prompt = ("Review this proposed plan for the mail below. "
              "Output ONLY the verdict JSON object.\n"
              f"Mail kind: {kind}\n"
              f"Mail: {json.dumps(mail)}\n"
              f"Proposed plan: {plan.model_dump_json()}")
    try:
        result = reviewer.run(prompt)
    except Exception:
        return None
    try:
        verdict = result.output
        return {"verdict": verdict.verdict,
                "reasons": list(verdict.reasons)}
    except (AttributeError, ValueError):
        return None


def reviewer_handoff(reviewer: Agent) -> Handoff:
    """The SDK-native delegation handle for the reviewer (transfer tool
    ``transfer_to_reviewer`` — derived from the reviewer's agent name).
    Provided for the direct-mode agent and the tests; the propose path
    invokes the reviewer in code instead."""
    return Handoff(target=reviewer,
                   description="Delegate a plan to the safety reviewer.")
