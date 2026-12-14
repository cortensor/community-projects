#!/usr/bin/env python3
"""One-run OddsScout demo: all four behaviours visible in a single run.

  [1/4] model extraction   — unstructured announcement -> structured contest
  [2/4] ranking + filters  — win-odds sort; paid / closed / below-threshold /
                             already-entered contests dropped with reasons
  [3/4] model brief        — explanation written from pre-computed numbers
  [4/4] approval + dedup   — dangerous=True write behind the approval
                             callback, then a re-scan proving the ledger
                             now dedups the contest just entered

Usage:
  NO_PROXY=localhost,127.0.0.1 .venv/bin/python scripts/demo.py --with-model
  .venv/bin/python scripts/demo.py            # deterministic, no model
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oddsscout.core import Contest, EnteredLedger, filter_contests, rank_contests  # noqa: E402

MIN_ODDS = 0.001  # 0.1% floor: below this, entry time is better spent elsewhere


def banner(step: str, title: str) -> None:
    print(f"\n[{step}] {title}", flush=True)


def show(ranked, dropped) -> None:
    for i, c in enumerate(ranked, 1):
        print(f"  {i}. {c.name}: {c.win_probability:.4%} "
              f"({c.paid_places}/{c.participants}), pool ${c.prize_pool_usd:g}, "
              f"EV ${c.expected_value_usd:.4f}, closes in {c.deadline_days}d")
    for c, reason in dropped:
        print(f"     dropped: {c.name} ({reason})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-model", action="store_true",
                    help="real model via OpenMinion (extract / explain / approve)")
    ap.add_argument("--ledger", default=str(ROOT / "demo-entered.json"))
    args = ap.parse_args()
    t0 = time.time()

    # Fresh ledger seeded with one contest entered on a previous run.
    shutil.copy(ROOT / "examples" / "entered-seed.json", args.ledger)
    ledger = EnteredLedger(args.ledger)
    contests = [Contest(**row) for row in
                json.loads((ROOT / "examples" / "contests.json").read_text())]
    print(f"OddsScout demo — {len(contests)} structured contests + 1 announcement; "
          f"ledger already holds: {sorted(ledger.names)}")

    banner("1/4", "Model extraction: unstructured announcement -> fields")
    blurb = (ROOT / "examples" / "blurb.txt").read_text()
    print("  announcement:", " ".join(blurb.split())[:140], "...")
    if args.with_model:
        from oddsscout.agent_layer import extract_contest
        extracted = extract_contest(blurb)
    else:
        extracted = Contest(**json.loads(
            (ROOT / "examples" / "blurb-extracted.json").read_text()))
        print("  (deterministic mode: pre-extracted fields, no model call)")
    print(f"  extracted: {extracted.name}, fee ${extracted.entry_fee_usd:g}, "
          f"pool ${extracted.prize_pool_usd:g}, {extracted.paid_places} places, "
          f"{extracted.participants} participants, closes in {extracted.deadline_days}d")
    contests.append(extracted)

    banner("2/4", f"Ranking + filters (free only, odds >= {MIN_ODDS:.1%}, dedup)")
    kept, dropped = filter_contests(contests, free_only=True,
                                    min_win_probability=MIN_ODDS,
                                    entered_names=ledger.names)
    ranked = rank_contests(kept)
    show(ranked, dropped)
    print("  Note: the $5,000 Mega Logo Lottery ranks last on odds and is "
          "filtered out;\n  the $50 Tiny Sticker Jam wins on 5/80 = 6.25%.")

    banner("3/4", "Model brief (numbers pre-computed; model only explains)")
    if args.with_model:
        from oddsscout.agent_layer import explain_ranking
        print(" ", explain_ranking(ranked).replace("\n", "\n  "))
    else:
        print(f"  (deterministic mode) Top pick: {ranked[0].name} at "
              f"{ranked[0].win_probability:.2%} — best odds, free, "
              f"closes in {ranked[0].deadline_days} days.")

    banner("4/4", "Approval-gated write + ledger dedup")
    top = ranked[0].name
    if args.with_model:
        from oddsscout.agent_layer import mark_entered_with_approval
        print(" ", mark_entered_with_approval(top, ledger, approve=True))
    else:
        print(f"  [approval] mark_entered({top!r}) -> yes (deterministic mode)")
        ledger.mark_entered(top)
    print(f"  ledger now holds: {sorted(EnteredLedger(args.ledger).names)}")
    kept2, dropped2 = filter_contests(contests, free_only=True,
                                      min_win_probability=MIN_ODDS,
                                      entered_names=EnteredLedger(args.ledger).names)
    print("  re-scan after entry (top pick must now be deduped):")
    show(rank_contests(kept2), dropped2)

    print(f"\nDone in {time.time() - t0:.0f}s. "
          f"Model: {'real, via OpenMinion' if args.with_model else 'none (deterministic)'}; "
          "all odds/EV math by deterministic code.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
