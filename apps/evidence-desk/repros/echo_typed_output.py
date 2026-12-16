#!/usr/bin/env python3
"""output_type + echo provider: validation error on echoed text."""
from _common import echo_config
from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel


class Review(BaseModel):
    decision: str
    reason: str


try:
    with Agent(
        instructions="Return JSON matching the requested schema.",
        output_type=Review,
        session_id="repro-echo-typed",
        config_path=echo_config(),
    ) as agent:
        result = agent.run("Review the demo.", timeout_seconds=60)
    print("output:", result.output)
    print("thread_id:", result.thread_id)
    print("run_id:", result.run_id)
except AgentOutputValidationError as exc:
    print("AgentOutputValidationError, raw_text:", repr(exc.raw_text))
    print("OBSERVED on 0.1.25: echo text fails schema validation; no clear")
    print("'echo cannot produce structured output' signal.")
