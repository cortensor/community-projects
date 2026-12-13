"""BountyScout — an OpenMinion agent that triages hackathon/bounty listings.

Workflow: read a markdown scan of open bounties, extract each entry's
deadline/prize/eligibility with a deterministic tool, then let the model
rank them for a solo builder in China (free entry, no card/KYC at signup).
"""
import re, sys
from pathlib import Path
from openminion import Agent, ProviderError, TurnTimeoutError, tool

SCAN = Path(__file__).with_name("bounties.md")

@tool(min_scope="READ_ONLY", idempotent=True)
def list_bounties() -> str:
    """Return the raw bounty scan markdown (name, prize, deadline, rules)."""
    return SCAN.read_text(encoding="utf-8")[:12000]

@tool(min_scope="READ_ONLY", idempotent=True)
def days_left(deadline: str) -> str:
    """Compute days from today to an ISO deadline date (YYYY-MM-DD)."""
    from datetime import date
    y, m, d = map(int, deadline.split("-"))
    return str((date(y, m, d) - date.today()).days)

def main() -> int:
    try:
        with Agent(
            instructions="You are BountyScout. Read the sample file with list_bounties, call days_left for the three nearest deadlines in the file, then rank the top 3 free-entry entries for a solo builder in a markdown table with name, prize, deadline, days left, and fit or blocker.",
            tools=[list_bounties, days_left],
            forced_tools=["list_bounties"],
            session_id="bounty-scout-demo",
        ) as agent:
            result = agent.run("Read the sample file with list_bounties and summarize the entries in a table.", timeout_seconds=120)
            print(result.text)
            print(f"\nsession={result.session_id}")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}")
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
