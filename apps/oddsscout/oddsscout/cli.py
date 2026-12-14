"""OddsScout CLI: rank free contests by win odds, dedup against a ledger.

Examples:
  python -m oddsscout.cli --input examples/contests.json
  python -m oddsscout.cli --blurb examples/blurb.txt --with-model
  python -m oddsscout.cli --input examples/contests.json --mark-entered "Winter Meme Sprint"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import Contest, EnteredLedger, filter_contests, rank_contests


def load_contests(path: str) -> list[Contest]:
    data = json.loads(Path(path).read_text())
    return [Contest(**row) for row in data]


def print_ranking(ranked: list[Contest], dropped) -> None:
    print("Ranked contests (win odds = paid places / participants):")
    for i, c in enumerate(ranked, 1):
        print(
            f"{i}. {c.name}: {c.win_probability:.4%} "
            f"({c.paid_places}/{c.participants}), pool ${c.prize_pool_usd:g}, "
            f"EV ${c.expected_value_usd:.4f}, fee ${c.entry_fee_usd:g}"
        )
    for c, reason in dropped:
        print(f"   dropped: {c.name} ({reason})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="oddsscout")
    ap.add_argument("--input", help="JSON list of structured contests")
    ap.add_argument("--blurb", help="unstructured announcement text file")
    ap.add_argument("--with-model", action="store_true",
                    help="use the OpenMinion model layer (extract/explain)")
    ap.add_argument("--ledger", default="entered.json")
    ap.add_argument("--min-odds", type=float, default=0.0,
                    help="minimum win probability, e.g. 0.001 for 0.1%%")
    ap.add_argument("--mark-entered", metavar="NAME",
                    help="record NAME as entered (approval-gated write)")
    ap.add_argument("--yes", action="store_true",
                    help="approve the write without prompting")
    args = ap.parse_args(argv)

    ledger = EnteredLedger(args.ledger)

    if args.mark_entered:
        approve = args.yes
        if not approve:
            answer = input(f"Mark {args.mark_entered!r} as entered? [y/N] ")
            approve = answer.strip().lower() in {"y", "yes"}
        if args.with_model:
            from .agent_layer import mark_entered_with_approval

            print(mark_entered_with_approval(args.mark_entered, ledger, approve))
        elif approve:
            print("recorded" if ledger.mark_entered(args.mark_entered)
                  else "already recorded")
        else:
            print("not approved; nothing written")
        return 0

    contests: list[Contest] = []
    if args.input:
        contests += load_contests(args.input)
    if args.blurb:
        text = Path(args.blurb).read_text()
        if args.with_model:
            from .agent_layer import extract_contest

            contests.append(extract_contest(text))
        else:
            print("error: --blurb needs --with-model for extraction",
                  file=sys.stderr)
            return 2
    if not contests:
        ap.error("give --input and/or --blurb")

    kept, dropped = filter_contests(
        contests,
        free_only=True,
        min_win_probability=args.min_odds,
        entered_names=ledger.names,
    )
    ranked = rank_contests(kept)
    print_ranking(ranked, dropped)

    if args.with_model and ranked:
        from .agent_layer import explain_ranking

        print("\nModel brief:")
        print(explain_ranking(ranked))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
