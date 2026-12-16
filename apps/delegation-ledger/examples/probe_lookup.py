"""Probe: the quickstart-shaped forced-tool run and its real cost.

Measured 2026-12-16 on a 2-core server, qwen2.5:1.5b via Ollama:
78.9s, llm_calls 8, input_tokens 16221, tool_calls 1, correct answer.
Needs ollama.json next to it (see README routes) and openminion==0.1.25.
"""
import time

from openminion import Agent, ProviderError, TurnTimeoutError, tool

calls = []


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""
    calls.append(order_id)
    return f"order {order_id}: ready for pickup at the Addis Ababa depot"


t0 = time.time()
try:
    with Agent(
        instructions="Use lookup_order and answer in one sentence.",
        tools=[lookup_order], forced_tools=["lookup_order"],
        session_id="probe-lookup", config_path="ollama.json",
    ) as agent:
        result = agent.run("Check order A-104", timeout_seconds=280)
        print(round(time.time() - t0, 1), "TEXT:", result.text)
        print("session", result.session_id, "run", result.run_id)
        print("stats", result.stats, "calls", calls)
except ProviderError as exc:
    print("provider failed:", exc.code, exc.message)
except TurnTimeoutError as exc:
    print("turn timed out:", exc)
