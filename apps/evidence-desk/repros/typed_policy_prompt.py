#!/usr/bin/env python3
"""Typed-output prompt starting with 'Approve' routed to policy confirmation.

Needs a real model. Neutral phrasing ("Facts: ... Give your review decision")
returns valid JSON for the same schema.
"""
from _common import real_config
from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel


class Review(BaseModel):
    decision: str
    reason: str


try:
    with Agent(
        instructions="Return JSON matching the requested schema.",
        output_type=Review,
        session_id="repro-typed-policy",
        config_path=real_config(),
    ) as agent:
        result = agent.run("Approve a demo with passing tests.", timeout_seconds=240)
    print("output:", result.output)
    print("thread_id:", result.thread_id)
    print("run_id:", result.run_id)
except AgentOutputValidationError as exc:
    print("AgentOutputValidationError, raw_text:", repr(exc.raw_text[:300]))
    print("OBSERVED on 0.1.25: reply was a policy-confirmation prompt")
    print("('...reply yes ... or no or deny to cancel'), not JSON.")
