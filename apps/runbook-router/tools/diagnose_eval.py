"""Quick offline diagnostic: run the fixed set and print per-item pass/fail.

Same scoring as ``runbook-router bench`` but printed as a compact list, which is
what you want while tuning runbook text or the fixture baseline.

    python tools/diagnose_eval.py [--condition s20] [--verbose]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from runbook_router.bench import EvalDataset, resolve_conditions, run_condition, score_item  # noqa: E402
from runbook_router.catalog import load_runbooks  # noqa: E402
from runbook_router.model import ScriptedModel  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", default="s20")
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    dataset = EvalDataset.load(ROOT / "bench" / "eval_dataset.json")
    documents = load_runbooks(ROOT / "runbooks")
    resolved = resolve_conditions(dataset, documents, only=[args.condition])
    docs = resolved[args.condition]
    skills = {document.name.replace("_", "-").lower() for document in docs}
    items = dataset.items_for(args.condition, skills)

    outcomes = run_condition(
        name=args.condition,
        documents=docs,
        items=items,
        model_factory=lambda _sid: ScriptedModel(),
        k=args.k,
    )
    failures = 0
    for outcome in outcomes:
        mark = "PASS" if outcome.passed else "FAIL"
        if not outcome.passed:
            failures += 1
        cited = ",".join(outcome.cited) or "-"
        print(f"{mark} {outcome.item.id:4} {outcome.item.kind:24} status={outcome.status:21} cited={cited}")
        if args.verbose or not outcome.passed:
            print(f"     routed={outcome.routed} coverage={outcome.coverage} reasons={outcome.reasons}")
            if outcome.item.status == "insufficient_runbook":
                print(f"     missing={outcome.missing}")
            else:
                print(f"     reply={outcome.raw_reply[:220]}")
    print(f"\n{len(outcomes) - failures}/{len(outcomes)} passed in {args.condition}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
