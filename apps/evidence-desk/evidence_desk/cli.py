"""Command line interface.

Examples:
    python -m evidence_desk verify \
        --claim "Northwind Rail revenue rose 12% to $4.2 million" \
        --source fixtures/northwind-release.md \
        --packet out/packet.md --approve

Provider selection is via environment (see evidence_desk.config):
    EVIDENCE_DESK_BASE_URL / EVIDENCE_DESK_MODEL / EVIDENCE_DESK_API_KEY
Without them the echo provider is used and verdicts are deterministic.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from .memory_store import ClaimMemory
from .workflow import verify_claim


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evidence_desk")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="Verify one claim against sources")
    verify.add_argument("--claim", required=True)
    verify.add_argument("--source", action="append", required=True,
                        help="Source file path or URL (repeatable)")
    verify.add_argument("--memory-db", default=".evidence-desk/claims.db")
    verify.add_argument("--workdir", default=".evidence-desk")
    verify.add_argument("--packet", default=None, help="Write submission packet here")
    group = verify.add_mutually_exclusive_group()
    group.add_argument("--approve", action="store_true",
                       help="Approve the packet write (human approval)")
    group.add_argument("--deny", action="store_true",
                       help="Deny the packet write (default)")
    verify.add_argument("--reference-time", default=None,
                        help="ISO timestamp used as 'now' for freshness")
    verify.add_argument("--window-hours", type=float, default=36.0)
    verify.add_argument("--pace-seconds", type=float, default=0.0,
                        help="Sleep between model turns (rate-limited providers)")
    args = parser.parse_args(argv)

    reference = None
    if args.reference_time:
        reference = datetime.fromisoformat(args.reference_time)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)

    with ClaimMemory(args.memory_db) as memory:
        result = verify_claim(
            args.claim,
            args.source,
            memory=memory,
            workdir=args.workdir,
            reference_time=reference,
            window_hours=args.window_hours,
            packet_path=args.packet,
            approval_callback=(lambda *_: True) if args.approve else (lambda *_: False),
            pace_seconds=args.pace_seconds,
        )
    print(json.dumps(result.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
