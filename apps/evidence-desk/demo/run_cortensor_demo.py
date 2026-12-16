#!/usr/bin/env python3
"""EvidenceDesk on a real Cortensor page (not a fixture).

Verifies two claims against the live Hackathon #5 docs page fetched via
``--source https://...`` grounding (HTML text-extracted, exact quote
offsets into the extracted text):

  1. "Cortensor Hackathon #5 first place prize is $500 paid in $COR"
     -> supported
  2. "Cortensor Hackathon #5 first place prize is $5,000 paid in $COR"
     -> unsupported (figure mismatch: page says $500)

The page is reference documentation (last updated 2026-10-07), so the
freshness window is 90 days instead of the 36h evidence-mining default;
that choice is printed, not hidden.

Zero-key (echo, deterministic verdicts labelled):
    python demo/run_cortensor_demo.py

Real model:
    EVIDENCE_DESK_BASE_URL=... EVIDENCE_DESK_MODEL=... \
    EVIDENCE_DESK_API_KEY=... \
    python demo/run_cortensor_demo.py --pace-seconds 45
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evidence_desk.config import settings_from_env
from evidence_desk.memory_store import ClaimMemory
from evidence_desk.workflow import verify_claim

ROOT = Path(__file__).resolve().parent.parent
SOURCE_URL = "https://docs-v2.cortensor.network/ecosystem/hackathon-5/"
WINDOW_HOURS = 90 * 24  # reference docs, not breaking evidence
CASES = [
    ("supported-500",
     "Cortensor Hackathon #5 first place prize is $500 paid in $COR",
     "supported"),
    ("unsupported-5000",
     "Cortensor Hackathon #5 first place prize is $5,000 paid in $COR",
     "unsupported"),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pace-seconds", type=float, default=0.0)
    args = parser.parse_args()

    settings = settings_from_env()
    print(f"EvidenceDesk Cortensor demo — provider: {settings.describe()}")
    print(f"source (real page, fetched live): {SOURCE_URL}")
    print(f"fetched: {datetime.now(timezone.utc).isoformat()}")
    print(f"freshness window: {WINDOW_HOURS}h (90d, reference docs)")
    print("=" * 72)

    workdir = ROOT / ".evidence-desk-cortensor-demo"
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)

    failures = 0
    with ClaimMemory(workdir / "claims.db") as memory:
        for index, (case_id, claim, expected) in enumerate(CASES, start=1):
            print(f"\n[{index}/{len(CASES)}] {case_id}: {claim}")
            result = verify_claim(
                claim,
                [SOURCE_URL],
                memory=memory,
                settings=settings,
                workdir=workdir,
                session_id=f"evidencedesk-cortensor-{index}",
                window_hours=WINDOW_HOURS,
                pace_seconds=args.pace_seconds,
            )
            v = result.verdict
            print(f"  verdict={v.verdict} confidence={v.confidence:.2f} "
                  f"mode={result.mode}")
            for q in v.supporting_quotes[:2]:
                print(f"  quote [{q.source_id} @{q.start}:{q.end}] "
                      f"\"{q.text[:240]}\"")
            print(f"  figures matched={v.figure_check.matched_figures} "
                  f"mismatched={v.figure_check.mismatched_figures}")
            print(f"  freshness: {v.freshness.note}")
            print(f"  reviewer agree={result.reviewer.agree}: "
                  f"{result.reviewer.reason}")
            for note in result.notes:
                print(f"  note: {note}")
            if result.stats:
                print(f"  stats: {json.dumps(result.stats)}")
            ok = v.verdict == expected
            print(f"  expected={expected} -> {'OK' if ok else 'MISMATCH'}")
            failures += 0 if ok else 1
            if args.pace_seconds and index < len(CASES):
                time.sleep(args.pace_seconds)

    print("\n" + "=" * 72)
    print(f"Cortensor demo {'PASSED' if failures == 0 else 'FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
