"""CLI: python -m garapan_watch.cli [--sample] [--no-model] [--approve]"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .agent import narrate_with_openminion, run_pipeline
from .brief import approval_gate, render_brief
from .collectors import ProjectStatus, today

ROOT = Path(__file__).resolve().parent.parent


def _previous(sample_dir: Path) -> list[ProjectStatus]:
    path = sample_dir / "previous.json"
    if not path.is_file():
        return []
    try:
        rows = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(rows, list):
        return []
    return [ProjectStatus(str(r["project"]), str(r.get("date", "")),
                          bool(r.get("ok", True)), str(r.get("headline", "")),
                          r["metrics"] if isinstance(r.get("metrics"), dict)
                          else {}, "previous.json")
            for r in rows if isinstance(r, dict) and "project" in r]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="garapan-watch")
    ap.add_argument("--date", default=None,
                    help="brief date YYYY-MM-DD (default: today; in sample "
                         "mode, the fixture date)")
    ap.add_argument("--sample", action="store_true",
                    help="use bundled sample fixtures (default if no live paths)")
    ap.add_argument("--proof-dir", type=Path)
    ap.add_argument("--cardinal-log", type=Path)
    ap.add_argument("--polyester-runs", type=Path)
    ap.add_argument("--no-model", action="store_true",
                    help="deterministic brief only, skip the OpenMinion turn")
    ap.add_argument("--approve", action="store_true",
                    help="human approval given (posting is a stub)")
    ap.add_argument("--out", type=Path, help="also write brief to this file")
    args = ap.parse_args(argv)

    if args.date is not None:
        from datetime import date as _date
        try:
            _date.fromisoformat(args.date)
        except ValueError:
            ap.error(f"--date must be YYYY-MM-DD, got {args.date!r}")
    sample_dir = ROOT / "sample_data" if (args.sample or not (
        args.proof_dir or args.cardinal_log or args.polyester_runs)) else None
    # Sample fixtures are a fixed snapshot: date the brief by the data, not
    # by whenever someone re-runs the demo.
    brief_date = args.date or ("2026-12-13" if sample_dir else today())
    statuses, anomalies = run_pipeline(
        brief_date, sample_dir=sample_dir, proof_dir=args.proof_dir,
        cardinal_log=args.cardinal_log, polyester_runs=args.polyester_runs,
        previous=_previous(sample_dir) if sample_dir else None)
    if not statuses:
        print("no project statuses collected", file=sys.stderr)
        return 2

    narration = None
    if not args.no_model:
        try:
            narration = narrate_with_openminion(statuses, anomalies)
        except RuntimeError as exc:
            # A provider outage must not kill the daily brief.
            print(f"warning: model narration failed ({exc}); "
                  "deterministic brief only", file=sys.stderr)
    brief = render_brief(brief_date, statuses, anomalies, narration)
    print(brief)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(brief)
        print(f"brief written to {args.out}")
    print("gate:", approval_gate(brief, args.approve))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
