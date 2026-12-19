"""Command line: `python -m outlast report <store.db> [--outbox <outbox.db>] [--json]`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from outlast.report import NotAStore, render, summarize, summarize_outbox


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m outlast")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser(
        "report",
        help="summarise a job store and, or, a sender's outbox",
        description="Summarise what a job store and a sender's outbox recorded. The files are only read.",
    )
    report.add_argument("store", nargs="?", type=Path, help="a job store, for example jobs.db")
    report.add_argument("--outbox", type=Path, help="a sender's outbox")
    report.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = parser.parse_args(argv)

    if args.store is None and args.outbox is None:
        print("report: give a job store, an outbox (--outbox), or both", file=sys.stderr)
        return 2
    try:
        store = summarize(args.store) if args.store is not None else None
        outbox = summarize_outbox(args.outbox) if args.outbox is not None else None
    except NotAStore as exc:
        print(f"report: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"store": store, "outbox": outbox}, indent=2))
    else:
        print(render(store, outbox))
    return 0


if __name__ == "__main__":
    sys.exit(main())
