#!/usr/bin/env python3
"""Smoke test: one real model-backed Agent turn via OpenRouter (free tier).

Requires OPENROUTER_API_KEY in the environment.
"""
import os
import sys

# Same NO_PROXY sanitisation as run_demo.py (see docs/BUILDING_BLOCKS_TESTED.md).
for _key in ("NO_PROXY", "no_proxy"):
    _raw = os.environ.get(_key, "")
    if _raw:
        os.environ[_key] = ",".join(e for e in _raw.split(",") if not e.strip().startswith("["))

if not os.environ.get("OPENROUTER_API_KEY", "").strip():
    raise SystemExit("Set OPENROUTER_API_KEY first.")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from openminion import Agent, tool


@tool(min_scope="READ_ONLY", idempotent=True)
def hello_tool(name: str = "world") -> str:
    """Return a short greeting."""
    return f"hello {name}"


with Agent(
    config_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "agents.json"),
    agent_id="stock-qc",
    model="openrouter/free",
    instructions="Use hello_tool and answer in one short sentence.",
    tools=[hello_tool],
    forced_tools=["hello_tool"],
    session_id="smoke-test",
) as agent:
    result = agent.run("Say hello to the Cortensor hackathon.")
print("REPLY:", result.text)
print("SESSION:", result.session_id)
