"""Smoke test: one OpenMinion SDK run through the Pollinations provider.

Verifies: config loads, provider answers, a tool is called, session works.
Usage: OPENAI_COMPATIBLE_API_KEY=not-needed .venv/bin/python smoke.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from openminion import Agent, ProviderError, tool


@tool(min_scope="READ_ONLY", idempotent=True)
def echo_fact(topic: str) -> str:
    """Return one canned fact about a topic."""
    return f"fact about {topic}: the sky is blue"


def main() -> int:
    config = os.path.join(os.path.dirname(__file__), ".openminion", "agents.json")
    try:
        with Agent(
            config_path=config,
            agent_id="pr-saring",
            instructions="Use echo_fact and answer in one short sentence.",
            tools=[echo_fact],
            forced_tools=["echo_fact"],
            session_id="smoke-test",
        ) as agent:
            result = agent.run("Tell me a fact about the sky")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1
    print("TEXT:", result.text)
    print("SESSION:", result.session_id)
    print("STATS:", result.stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
