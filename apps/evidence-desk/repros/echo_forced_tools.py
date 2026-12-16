#!/usr/bin/env python3
"""forced_tools + echo provider: tool silently never called."""
from _common import echo_config, print_ids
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
    forced_tools=["lookup_order"],
    session_id="repro-echo-forced",
    config_path=echo_config(),
) as agent:
    result = agent.run("Check order A-104", timeout_seconds=60)

print("reply:", result.text)
print("tool calls seen by the function:", calls)
print("stats:", result.stats)
print_ids(result)
print("EXPECTED (docs imply forced tool runs): calls == ['A-104']")
print("OBSERVED on 0.1.25: calls == [], tool_calls == 0, reply echoes input")
