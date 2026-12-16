"""Probe: does output_type change routing to the act/tool path?

Run from a folder with ollama.json (see README) and openminion==0.1.25.
"""
import time

from pydantic import BaseModel

from openminion import Agent, AgentOutputValidationError, tool

calls = []


@tool(min_scope="READ_ONLY", idempotent=True)
def search_ledger(query: str) -> str:
    """Search prior delegation receipts for related tasks. Plain keywords."""
    calls.append(query)
    print("TOOL search_ledger", query, flush=True)
    return "No prior receipts match. The ledger holds 0 entries."


class Brief(BaseModel):
    verdict: str
    priority: str
    summary: str
    next_steps: list[str]
    risks: list[str]


t0 = time.time()
try:
    with Agent(
        instructions="You triage operations tasks. Call search_ledger first. "
                     "Then return JSON matching the schema.",
        tools=[search_ledger], forced_tools=["search_ledger"],
        output_type=Brief, session_id="probe-typed-tools-2",
        config_path="ollama.json",
    ) as agent:
        r = agent.run(
            "Check the ledger for prior receipts about webhook duplicates, "
            "then triage this ticket: Payment webhook retries are "
            "duplicating orders. Two merchants affected, error WH-502.",
            timeout_seconds=280)
        print(round(time.time() - t0, 1), "TEXT:", r.text[:600])
        print("OUTPUT:", r.output)
        print("stats", r.stats, "calls", calls)
except AgentOutputValidationError as exc:
    print(round(time.time() - t0, 1), "VALIDATION raw:", repr(exc.raw_text)[:600])
    print("calls", calls)
