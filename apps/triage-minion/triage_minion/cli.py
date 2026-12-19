"""CLI entry point: python -m triage_minion --inbox data/inbox.jsonl --out out"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .bootstrap import ensure_config
from .pipeline import TriageMinion
from .store import Store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage_minion", description=__doc__)
    ap.add_argument("--inbox", default="data/inbox.jsonl")
    ap.add_argument("--out", default="out")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--approve-high", action="store_true",
                    help="queue high-risk replies too (normally refused)")
    ap.add_argument("--no-digest", action="store_true", help="skip the Agent digest turn")
    args = ap.parse_args(argv)

    cfg = ensure_config(".")
    print(f"[triage_minion] runtime config {cfg}")
    inbox = Path(args.inbox)
    store = Store(inbox.parent)
    minion = TriageMinion(store)
    print(f"[triage_minion] session={minion.session_id} inbox={inbox} tickets<= {args.limit}")
    report = minion.run(limit=args.limit, approve_high=args.approve_high,
                        agent_digest=not args.no_digest)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[triage_minion] tickets={report['tickets']} queued={report['queued']} "
          f"needs_human={report['needs_human']} elapsed={report['elapsed_s']}s")
    for r in report["records"]:
        print(f"  {r['ticket_id']:6} {r['category']:9} {r['urgency']:6} risk={r['risk']:6} "
              f"owner={r['owner']:5} queued={r['queued']}")
    if report["digest"]:
        print("--- digest ---")
        print(report["digest"][:600])
    print(f"[triage_minion] report -> {out / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
