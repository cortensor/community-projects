"""One audit in the terminal (check-audit)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .catalog import GOALS, PACKS
from .engine import Minds, audit, minds_for
from .intake import IntakeError
from .report import to_markdown
from .scanners import ScanError, run_docker, run_local


def main() -> int:
    parser = argparse.ArgumentParser(prog="check-audit", description="Check a project.")
    parser.add_argument("source", help="public GitHub link, or a folder of yours")
    parser.add_argument("--pack", action="append", choices=PACKS, help="default: all")
    parser.add_argument("--goal", action="append", choices=list(GOALS), help="one tool")
    parser.add_argument("--no-ai", action="store_true", help="only what the tools say")
    parser.add_argument("--judge", action="store_true", help="experimental: the AI also judges findings")
    parser.add_argument("--config", default=".openminion/agents.json")
    parser.add_argument("--model-name", default="configured model", help="shown in the report")
    parser.add_argument("--no-docker", action="store_true", help="use the tools on this machine")
    parser.add_argument("--out", type=Path, help="write the report here")
    args = parser.parse_args()

    if not args.no_ai and not Path(args.config).is_file():
        print(f"No model configured: {args.config} is missing.", file=sys.stderr)
        return 2
    goals = list(args.goal or [])
    if args.pack or not goals:
        goals += [g.id for g in GOALS.values() if g.pack in (args.pack or PACKS)]
    minds = Minds() if args.no_ai else minds_for(args.config, args.model_name, judge=args.judge)
    try:
        report = audit(
            args.source, goals, minds,
            run=run_local if args.no_docker else run_docker,
            progress=lambda news: isinstance(news, str) and print(news, file=sys.stderr),
        )
    except (IntakeError, ScanError) as exc:
        print(exc, file=sys.stderr)
        return 2
    text = to_markdown(args.source, report.results, report.unread)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 1 if any(r.outcome == "fail" for r in report.results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
