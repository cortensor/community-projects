#!/usr/bin/env python3
"""Orchestration overhead: one trivial tool turn, measured via stats.

Needs a real model (env vars, see repros/README.md). A single
"call one read-only tool and answer in one sentence" turn should be
~2 provider calls; on 0.1.25 result.stats shows several times that
(entry / freshness / reflect phases), which is brutal on
rate-limited tiers. Compare examples/real-model-transcript.md:
packet step llm_calls=14, ~111s.
"""
import time

from _common import print_ids, real_config
from openminion import Agent, tool

calls = []


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""
    calls.append(order_id)
    return f"order {order_id}: ready"


with Agent(
    instructions="Use lookup_order and answer in one sentence.",
    tools=[lookup_order],
    session_id="repro-overhead",
    config_path=real_config(),
) as agent:
    start = time.time()
    result = agent.run("Check order A-104", timeout_seconds=240)
    wall = time.time() - start

print("reply:", result.text[:200])
print("tool calls seen by the function:", calls)
print("stats:", result.stats)
print(f"wall_seconds: {wall:.1f}")
print_ids(result)
print("EXPECTED: ~2 LLM calls (decide + answer) for one trivial tool turn")
print("OBSERVED on 0.1.25: see stats above (llm_calls / input_tokens); "
      "no documented knob trims the extra phases for programmatic use")
