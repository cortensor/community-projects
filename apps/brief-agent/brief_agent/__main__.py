"""CLI: python -m brief_agent "topic" [--agent brief|brief-seek|brief-cortensor]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import run_brief


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="BriefAgent — research briefs with the OpenMinion SDK."
    )
    parser.add_argument("topic", help="Topic to research and brief.")
    parser.add_argument(
        "--agent",
        default="brief",
        choices=["brief", "brief-minimax", "brief-seek", "brief-cortensor"],
        help="Configured agent profile (model provider). Default: brief (hcnsec).",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to agents.json (default: agents.json next to this package).",
    )
    parser.add_argument("--session", default=None, help="OpenMinion session id.")
    parser.add_argument(
        "--timeout", type=float, default=600, help="Turn timeout in seconds."
    )
    args = parser.parse_args(argv)

    try:
        text = run_brief(
            args.topic,
            agent_id=args.agent,
            config_path=args.config,
            session_id=args.session,
            timeout_seconds=args.timeout,
        )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
