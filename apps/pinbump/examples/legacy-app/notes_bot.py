"""A small meeting-notes agent written against openminion 0.1.18.

This app is a fixture for PinBump's demo: it uses several OpenMinion surfaces
that changed between 0.1.18 and 0.1.25. It is not meant to be run as-is.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from openminion import Agent, AgentOutputValidationError, ProviderError, tool
from openminion.api.handoff import subagent
from openminion.modules.runtime.sandboxes import build_sandbox_adapter


class Summary(BaseModel):
    title: str
    actions: list[str]


@tool(min_scope="READ_ONLY", idempotent=True)
async def fetch_notes(meeting_id: str) -> str:
    """Return raw notes for a meeting."""
    await asyncio.sleep(0)
    return f"notes for {meeting_id}: ship v2 friday; alice owns docs"


def summarize(meeting_id: str) -> Summary | None:
    # 0.1.18 workaround: async tools were never awaited, so we resolve the
    # coroutine ourselves before handing text to the model.
    raw = asyncio.run(fetch_notes(meeting_id))
    with Agent(instructions="Summarize meeting notes.", output_type=Summary) as agent:
        checker = subagent(agent, name="checker", tools=[fetch_notes], timeout_seconds=60)
        try:
            result = agent.run(raw, timeout_seconds=90)
        except AgentOutputValidationError as exc:
            print("model returned bad JSON:", exc)
            return None
        except ProviderError as exc:
            print("provider failed:", exc.code)
            return None
        checker.run(f"Double-check: {result.text}")
        return result.output


def run_snippet(code: str) -> str:
    sandbox = build_sandbox_adapter("pyodide")
    return sandbox.run(code)


if __name__ == "__main__":
    print(summarize("weekly-42"))
