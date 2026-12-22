"""Deadline Sentinel: an OpenMinion agent that guards your hackathon deadlines.

Reads a JSON list of deadlines, computes urgency with deterministic tools,
asks for human approval before marking anything done, and writes a daily
brief. The model narrates; the tools do the arithmetic, so the numbers in
the brief are never hallucinated.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, ProviderError, tool

DATA = Path(os.environ.get("DEADLINE_SENTINEL_DATA", "data/deadlines.json"))


def _load() -> list[dict]:
    return json.loads(DATA.read_text())


def _save(items: list[dict]) -> None:
    DATA.write_text(json.dumps(items, indent=2) + "\n")


@tool(min_scope="READ_ONLY", idempotent=True)
def urgency_report(now_iso: str) -> str:
    """Return every open deadline with hours left and an urgency band.

    now_iso is the current time as an ISO-8601 string with timezone.
    Bands: OVERDUE, CRITICAL (<24h), SOON (<72h), OK.
    """
    now = datetime.fromisoformat(now_iso)
    rows = []
    for item in sorted(_load(), key=lambda x: x["due"]):
        if item.get("done"):
            continue
        due = datetime.fromisoformat(item["due"])
        hours = (due - now).total_seconds() / 3600
        band = (
            "OVERDUE" if hours < 0
            else "CRITICAL" if hours < 24
            else "SOON" if hours < 72
            else "OK"
        )
        rows.append(
            f"{band}: {item['name']} ({item['kind']}) due {item['due']} "
            f"— {hours:.1f}h left"
        )
    return "\n".join(rows) if rows else "No open deadlines."


@tool()  # WRITE_SAFE, not idempotent: default policy asks for approval
def mark_done(name: str) -> str:
    """Mark one deadline done by exact name. Requires human approval."""
    items = _load()
    for item in items:
        if item["name"] == name:
            item["done"] = True
            _save(items)
            return f"Marked done: {name}"
    return f"No deadline named {name!r}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", default=None, help="Configured agent id")
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Approve write tools (mark_done) for this run",
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        default="Give me today's deadline brief, most urgent first.",
    )
    args = parser.parse_args()

    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    approvals: list[str] = []

    def approval_callback(request) -> bool:
        label = getattr(request, "tool_name", None) or str(request)
        approvals.append(str(label))
        print(f"[approval requested: {label}] -> {'approved' if args.approve else 'denied'}")
        return args.approve

    try:
        with Agent(
            agent_id=args.agent,
            instructions=(
                "You are Deadline Sentinel. Always call urgency_report with "
                f"now_iso={now_iso!r} first, then write a short brief from "
                "its exact numbers. Never invent hours or dates. Only call "
                "mark_done when the user explicitly asks to mark something done."
            ),
            tools=[urgency_report, mark_done],
            forced_tools=["urgency_report"],
            session_id=os.environ.get("SENTINEL_SESSION","deadline-sentinel"),
        ) as agent:
            result = agent.run(args.prompt, approval_callback=approval_callback)
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1
    except TypeError:
        # Older/newer SDK without approval_callback on run(): retry plain.
        with Agent(
            agent_id=args.agent,
            instructions="Call urgency_report first, brief from its numbers.",
            tools=[urgency_report, mark_done],
            forced_tools=["urgency_report"],
            session_id=os.environ.get("SENTINEL_SESSION","deadline-sentinel"),
        ) as agent:
            result = agent.run(args.prompt)

    print("--- urgency_report (tool output) ---")
    print(urgency_report(now_iso))
    print("--- agent brief ---")
    print(result.text)
    print(f"session={result.session_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
