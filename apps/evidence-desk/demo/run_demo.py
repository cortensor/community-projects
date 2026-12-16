#!/usr/bin/env python3
"""EvidenceDesk demo: the full workflow in one run.

Story (fixtures/claims.json):
  1. A supported claim  -> verdict "supported", exact quotes, reviewer agrees,
     human approves -> submission packet written.
  2. A figure-mismatch claim (18% / $5.1M vs source 12% / $4.2M)
     -> verdict "unsupported".
  3. A paraphrase of claim 1 in a fresh process run -> duplicate memory flags
     it before any model spend.

Zero-key path (echo provider, deterministic verdicts labelled as such):
    python demo/run_demo.py

Real model path (any OpenAI-compatible endpoint):
    EVIDENCE_DESK_BASE_URL=https://api.openai.com/v1 \
    EVIDENCE_DESK_MODEL=gpt-4.1-mini \
    EVIDENCE_DESK_API_KEY=... \
    python demo/run_demo.py --pace-seconds 0

--pace-seconds sleeps between model turns; useful on rate-limited free tiers
(each OpenMinion turn is several provider calls).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evidence_desk.config import settings_from_env
from evidence_desk.memory_store import ClaimMemory
from evidence_desk.workflow import verify_claim

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pace-seconds", type=float, default=0.0)
    parser.add_argument("--keep-state", action="store_true",
                        help="Do not wipe demo state first (duplicate memory persists)")
    args = parser.parse_args()

    settings = settings_from_env()
    print(f"EvidenceDesk demo — provider: {settings.describe()}")
    print("=" * 72)

    workdir = ROOT / ".evidence-desk-demo"
    if workdir.exists() and not args.keep_state:
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    packet = workdir / "packet-supported.md"

    fixture = json.loads((ROOT / "fixtures" / "claims.json").read_text())
    reference = datetime.fromisoformat(fixture["reference_time"])
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)

    failures = 0
    with ClaimMemory(workdir / "claims.db") as memory:
        for index, case in enumerate(fixture["claims"], start=1):
            print(f"\n[{index}/3] {case['id']}: {case['claim']}")
            approve = case["id"] == "supported"
            result = verify_claim(
                case["claim"],
                [str(ROOT / s) for s in case["sources"]],
                memory=memory,
                settings=settings,
                workdir=workdir,
                session_id=f"evidencedesk-demo-{index}",
                reference_time=reference,
                packet_path=str(packet) if approve else None,
                approval_callback=(lambda *_: True) if approve else None,
                pace_seconds=args.pace_seconds,
            )
            v = result.verdict
            print(f"  verdict={v.verdict} confidence={v.confidence:.2f} mode={result.mode}")
            for q in v.supporting_quotes[:2]:
                print(f"  quote [{q.source_id} @{q.start}:{q.end}] \"{q.text}\"")
            print(f"  figures matched={v.figure_check.matched_figures} "
                  f"mismatched={v.figure_check.mismatched_figures}")
            print(f"  freshness: {v.freshness.note}")
            print(f"  duplicate: risk={v.duplicate.risk} similarity={v.duplicate.similarity}")
            print(f"  reviewer agree={result.reviewer.agree}: {result.reviewer.reason}")
            for note in result.notes:
                print(f"  note: {note}")
            if result.stats:
                print(f"  stats: {json.dumps(result.stats)}")
            ok = v.verdict == case["expected_verdict"]
            print(f"  expected={case['expected_verdict']} -> {'OK' if ok else 'MISMATCH'}")
            failures += 0 if ok else 1
            if args.pace_seconds and index < len(fixture["claims"]):
                import time

                time.sleep(args.pace_seconds)

    print("\n" + "=" * 72)
    print(f"Packet written: {packet.exists()} ({packet})")
    if packet.exists():
        print(packet.read_text())
    print(f"Demo {'PASSED' if failures == 0 else f'FAILED ({failures} mismatch)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
