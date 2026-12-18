"""deadline-scout: an OpenMinion SDK agent that triages a hackathon registry.

Reads a Markdown registry of opportunities (one bullet per item, with a
deadline date and prize), deterministically extracts and ranks the items by
deadline, then asks an OpenMinion Agent for a short action brief over the
ranked table. The deterministic layer owns dates and sorting; the model only
writes the brief, so a weak model cannot invent deadlines.

Run:
    openminion setup --provider openai --model <model> --no-chat   # once
    python deadline_scout.py samples/registry.md

Exit codes: 0 brief printed, 1 provider error, 2 no dated items found,
3 turn timeout, 5 no OpenMinion configuration in this directory.
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
import sys

from openminion import Agent, ProviderError, TurnTimeoutError, tool
from openminion.base.config.manager import ConfigManagerError

DATE_RE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
PRIZE_RE = re.compile(r"(\$[\d,]+(?:\.\d+)?[kK]?|\d[\d,]*\s*(?:USDT|USDC|BTC|ETH|COR))")

_state: dict = {"items": [], "brief": None}


def parse_registry(text: str) -> list[dict]:
    """Extract dated bullet items: title, deadline, prize text."""
    items = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(("- ", "* ")):
            continue
        m = DATE_RE.search(line)
        if not m:
            continue
        try:
            deadline = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        title = re.sub(r"\*\*|`", "", line[2:]).split(":")[0].split("(")[0].strip()
        prize = PRIZE_RE.search(line)
        items.append(
            {
                "title": title[:80],
                "deadline": deadline.isoformat(),
                "prize": prize.group(1) if prize else "",
            }
        )
    items.sort(key=lambda i: i["deadline"])
    return items


def ranked_table(items: list[dict], today: datetime.date) -> str:
    rows = []
    for i in items:
        days = (datetime.date.fromisoformat(i["deadline"]) - today).days
        rows.append(f"- {i['deadline']} ({days:+d}d) {i['title']} {i['prize']}".rstrip())
    return "\n".join(rows)


@tool(min_scope="READ_ONLY", idempotent=True)
def list_deadlines() -> str:
    """List the ranked hackathon deadlines extracted from the registry."""
    return ranked_table(_state["items"], datetime.date.today())


@tool(dangerous=True)
def archive_item(title: str) -> str:
    """Archive (skip) a registry item. Dangerous: requires user approval."""
    _state.setdefault("archived", []).append(title.strip())
    return f"archived: {title.strip()}"


@tool(min_scope="READ_ONLY", idempotent=True)
def submit_brief(brief: str) -> str:
    """Submit the final action brief (plain text, at most 8 lines)."""
    _state["brief"] = brief.strip()
    return "brief recorded"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("registry", help="Markdown registry file")
    ap.add_argument("--today", help="override today (YYYY-MM-DD), for demos/tests")
    args = ap.parse_args()

    text = pathlib.Path(args.registry).read_text(encoding="utf-8")
    items = parse_registry(text)
    if not items:
        print("no dated items found in registry", file=sys.stderr)
        return 2
    _state["items"] = items
    today = (
        datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    )
    table = ranked_table(items, today)
    print("Ranked deadlines (deterministic):")
    print(table)
    print()

    prompt = (
        "You are deadline-scout. Below is a ranked table of hackathon "
        "deadlines extracted from a registry. Today is "
        f"{today.isoformat()}.\n\n{table}\n\n"
        "Write an action brief of at most 8 lines: what to enter first and "
        "why, what to skip, and the single next action. Use only the table; "
        "do not invent dates or prizes. Call submit_brief with the brief."
    )
    try:
        with Agent(
            instructions="You triage hackathon deadlines. Be direct and brief.",
            tools=[list_deadlines, submit_brief, archive_item],
        ) as agent:
            result = agent.run(prompt)
    except ConfigManagerError as e:
        print(f"no OpenMinion configuration: {e}", file=sys.stderr)
        return 5
    except TurnTimeoutError as e:
        print(f"turn timeout: {e}", file=sys.stderr)
        return 3
    except ProviderError as e:
        print(f"provider error: {e}", file=sys.stderr)
        return 1

    brief = _state["brief"] or (result.text or "").strip()
    print("Action brief (OpenMinion agent):")
    print(brief)
    print()
    print(json.dumps({"items": len(items), "brief_via_tool": bool(_state["brief"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
