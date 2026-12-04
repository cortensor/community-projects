"""Score the agent (needs a model).

python eval.py [runs]
  demo_repo:  4 planted mismatches -> detected, correct fix, extra findings per run
  demo_clean: README is correct    -> any HIGH/MEDIUM finding is a false positive
"""
import sys
import time

from drift.agent import DriftReport
from openminion import ProviderError

from main import NoWorkDone, auto_approve_report, check

REPO = "demo_repo"
CLEAN_REPO = "demo_clean"
# (keyword in the claim, keyword the fix must name; None = any fix is fine)
EXPECTED = [("TODO_FILE", "TODO_PATH"), ("--done", "--all"), ("remove", "done"), ("export", None)]


def score(report: DriftReport) -> tuple[int, int, int]:
    found = fixed = 0
    matched = set()
    for key, fix in EXPECTED:
        hits = [i for i, f in enumerate(report.findings) if key in f.claim]
        if hits:
            found += 1
            matched.update(hits)
            if fix is None or any(fix in report.findings[i].suggested_fix for i in hits):
                fixed += 1
    return found, fixed, len(report.findings) - len(matched)


def main() -> None:
    if len(sys.argv) > 1 and not sys.argv[1].isdigit():
        print(__doc__)
        return
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    n = len(EXPECTED)
    for r in range(1, runs + 1):
        try:
            report = check(REPO, auto_approve_report, run_tag=f"-eval{time.time_ns()}")  # fresh session per run
        except (ProviderError, NoWorkDone) as exc:
            print(f"run {r}: failed ({type(exc).__name__}: {str(exc)[:120]})")
            continue
        if isinstance(report, str):
            print(f"run {r}: no structured output, raw reply: {report[:600]!r}")
            continue
        found, fixed, extra = score(report)
        print(f"run {r}: detected {found}/{n}, correct fix {fixed}/{n}, extra findings {extra}")
    for r in range(1, runs + 1):
        try:
            report = check(CLEAN_REPO, auto_approve_report, run_tag=f"-clean{time.time_ns()}")
        except (ProviderError, NoWorkDone) as exc:
            print(f"clean run {r}: failed ({type(exc).__name__})")
            continue
        if isinstance(report, str):
            print(f"clean run {r}: no structured output")
            continue
        bad = [f.claim for f in report.findings if f.severity.upper() in {"HIGH", "MEDIUM"}]
        print(f"clean run {r}: false positives {len(bad)} {bad[:3]}")


if __name__ == "__main__":
    main()
