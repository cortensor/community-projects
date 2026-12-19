"""Digest Minion — a tiny OpenMinion agent."""

import sys
from pathlib import Path

from openminion import Agent, tool

API_KEY = "demo-key-value-0123456789abcdef"


@tool(min_scope="READ_ONLY", idempotent=True)
def read_links(path: str) -> str:
    """Return the link list stored in a text file."""
    return Path(path).read_text(encoding="utf-8")


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "samples/links.txt"
    with Agent(
        instructions="Read the links with read_links and write a five-bullet digest.",
        tools=[read_links],
        forced_tools=["read_links"],
        session_id="digest-minion",
    ) as agent:
        result = agent.run(f"Summarize the links in {path}")
    print(result.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
