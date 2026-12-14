from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from openminion import Agent, ProviderError, TurnTimeoutError

from .compose import brief_to_json, compare_with_reference, compose_brief
from .tools import (
    LISTING_TOOLS,
    list_listings,
    reset_submissions,
    set_root,
    submitted_briefs,
    trace,
)

DEFAULT_TIMEOUT_SECONDS = 900

INSTRUCTIONS = """You write a structured intake brief for one contest listing note.
Work in this order, calling each tool once:
1. Call extract_fields with the note's file name.
2. Call flag_entry_blockers with the same file name.
3. Call submit_brief with the finished brief. Copy every value exactly from the tool results.
   Do not invent deadlines, prizes or links. Use an empty string for a missing text field.
   blocker_flags is the list flag_entry_blockers returned.
   summary is one short sentence.
4. After submit_brief says accepted, reply with the single word done.
"""


def run_agent(
    listing: Path,
    root: Path,
    config_path: Path,
    session_id: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict:
    """Run the OpenMinion Agent on one note and cross-check it against the deterministic composer."""
    set_root(root)
    reset_submissions()
    name = str(listing)
    message = (
        f"Write a ListingBrief for the listing note whose file name is {name}. "
        "Pass exactly that file name, with no directory, to the tools."
    )
    started = time.time()
    trace(f"agent start: session={session_id} note={name}")
    try:
        with Agent(
            instructions=INSTRUCTIONS,
            tools=LISTING_TOOLS,
            session_id=session_id,
            config_path=str(config_path),
        ) as agent:
            result = agent.run(message, timeout_seconds=timeout_seconds)
    except ProviderError as exc:
        return {"error": "provider", "code": exc.code, "message": exc.message}
    except TurnTimeoutError as exc:
        return {"error": "timeout", "message": str(exc)}
    except Exception as exc:  # ConfigError and other runtime faults
        return {"error": type(exc).__name__, "message": str(exc)}
    elapsed = round(time.time() - started, 1)
    trace(f"agent finished in {elapsed}s, state={result.run_state}")
    run = {
        "session_id": result.session_id,
        "run_state": result.run_state,
        "tool_calls": (result.stats or {}).get("tool_calls"),
        "elapsed_seconds": elapsed,
    }
    reference = compose_brief(name, root=root)
    submitted = submitted_briefs()
    if not submitted:
        return {
            "error": "no_brief_submitted",
            "text": result.text,
            "reference_brief": reference.model_dump(),
            "run": run,
        }
    model_brief = submitted[-1].model_copy(update={"source_path": reference.source_path})
    return {
        "brief": model_brief.model_dump(),
        "reference_check": compare_with_reference(model_brief, reference),
        "run": run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="listingbrief",
        description="Build a structured brief from a local contest listing note.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    compose_p = sub.add_parser("compose", help="Deterministic brief, no model.")
    compose_p.add_argument("listing", type=Path)
    compose_p.add_argument("--root", type=Path, default=None)

    list_p = sub.add_parser("list", help="List markdown notes in a root.")
    list_p.add_argument("root", type=Path)

    agent_p = sub.add_parser("agent", help="Run the OpenMinion Agent (needs a config).")
    agent_p.add_argument("listing", type=Path)
    agent_p.add_argument("--root", type=Path, default=None)
    agent_p.add_argument("--config", type=Path, required=True, help="Path to agents.json")
    agent_p.add_argument("--session-id", default=None,
                         help="Session id. Default: a fresh one per run, so earlier runs cannot leak into this one.")
    agent_p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS,
                         help="Seconds allowed for the whole agent turn (default %(default)s).")

    args = parser.parse_args(argv)

    if args.command == "list":
        set_root(args.root)
        print(list_listings())
        return 0
    if args.command == "compose":
        root = args.root.resolve() if args.root else args.listing.resolve().parent
        brief = compose_brief(args.listing.name if args.root is None else args.listing, root=root)
        print(brief_to_json(brief), end="")
        return 0
    if args.command == "agent":
        root = args.root.resolve() if args.root else args.listing.resolve().parent
        name = args.listing.name if args.root is None else str(args.listing)
        session_id = args.session_id or f"listing-brief-{int(time.time())}"
        payload = run_agent(Path(name), root, args.config, session_id, args.timeout)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 1 if "error" in payload else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
