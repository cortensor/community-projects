"""ShipDigest — a release-digest agent built on the OpenMinion 0.1 SDK.

Reads a project's CHANGELOG, asks the model to produce a structured
release digest (highlights, breaking changes, fixes), and prints the
digest. One workflow, repeatable.
"""
from pathlib import Path

from openminion.api import Agent

INSTRUCTIONS = """You are ShipDigest, a release-notes digest agent.
Given changelog text, produce a short structured digest with three
sections: Highlights, Breaking changes, Fixes. Be faithful to the text:
never invent entries that are not in the changelog."""


def main_agent():
    changelog = Path("sample_CHANGELOG.md").read_text(encoding="utf-8")
    agent = Agent(instructions=INSTRUCTIONS, name="shipdigest")
    return agent.run(f"Digest this changelog:\n\n{changelog}")


def main() -> None:
    print(main_agent().text)


if __name__ == "__main__":
    main()
