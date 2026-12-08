"""Offline SDK probes (echo provider, no network). Run: uv run python probes/probe_offline.py <echo agents.json>"""

from __future__ import annotations

import sys

import openminion
from openminion import Agent, tool

cfg = sys.argv[1]
calls: list[str] = []


@tool(min_scope="READ_ONLY", idempotent=True)
def ping(x: str) -> str:
    """Return pong."""
    calls.append(x)
    return "pong"


print("1. dir() lists lazy exports:", "ProviderError" in dir(openminion), "| in __all__:", "ProviderError" in openminion.__all__)

with Agent(config_path=cfg, tools=[ping], forced_tools=["ping"], instructions="Call ping.") as agent:
    r = agent.run("hello", session_id="probe-forced")
print("2. forced_tools=['ping'] -> tool called:", bool(calls), "| run_state:", r.run_state)
print("   metadata keys:", sorted(r.metadata)[:12])
print("3. result.text:", repr(r.text))

try:
    Agent(config_path="/nonexistent/agents.json").run("x")
except Exception as exc:  # noqa: BLE001
    print("4. missing config ->", type(exc).__module__ + "." + type(exc).__name__,
          "| ProviderError?", isinstance(exc, openminion.ProviderError))
