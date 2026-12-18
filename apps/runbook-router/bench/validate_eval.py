"""Validate the fixed evaluation dataset against the runbooks on disk.

Thin wrapper over :mod:`runbook_router.evalcheck` so the check can run from a
fresh checkout before the package is installed:

    python3 bench/validate_eval.py
    OK: dataset matches runbooks (20 runbooks, 26 items)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from runbook_router.catalog import load_runbooks  # noqa: E402
from runbook_router.evalcheck import load_dataset, validate_dataset  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(ROOT / "bench" / "eval_dataset.json"))
    parser.add_argument("--runbooks", default=str(ROOT / "runbooks"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    dataset = load_dataset(args.dataset)
    documents = load_runbooks(args.runbooks)
    problems = validate_dataset(dataset, documents)
    if args.json:
        print(
            json.dumps(
                {"ok": not problems, "problems": problems, "runbooks": len(documents)},
                ensure_ascii=False,
                indent=2,
            )
        )
    elif problems:
        print(f"FAIL: {len(problems)} problem(s)")
        for problem in problems:
            print(f" - {problem}")
    else:
        print(
            f"OK: dataset matches runbooks ({len(documents)} runbooks, "
            f"{len(dataset.get('items') or [])} items)"
        )
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
