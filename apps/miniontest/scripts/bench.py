"""Reproducibility benchmark: run MinionTest N times per example and score the outcome.

Each example module has exactly one seeded defect (ground truth below). Each reported source bug is checked
by an ORACLE: its test is re-run against bench/oracle (same module, seeded bug fixed).
Passes there -> true positive (caused by the seeded bug). Still fails -> false positive.
SUCCESS = at least one true positive and no false positive.
Writes are auto-approved. Results are appended to bench/results.jsonl.

Run:  uv run python scripts/bench.py --runs 3
"""

import argparse
import contextlib
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openminion import ProviderError

from miniontest import pipeline

GROUND_TRUTH = {
    "examples/pricing.py": "shipping_cost",  # 100.00 should ship free (uses > instead of >=)
    "examples/inventory.py": "normalize_sku",  # does not strip surrounding whitespace
    "examples/billing.py": "split_bill",  # extra cents go to the last shares, not the first (sum still right)
    "examples/grades.py": "parse_percent",  # clamps out-of-range values instead of raising ValueError
}
RESULTS = Path("bench/results.jsonl")
ORACLE_DIR = Path("bench/oracle")
RUNS_DIR = Path("bench/runs")


def provider_and_model() -> tuple[str, str]:
    cfg = json.loads(Path(".openminion/agents.json").read_text(encoding="utf-8"))
    agent = cfg["agents"][cfg["default_agent"]]
    provider = agent.get("provider", "?")
    return provider, cfg["providers"].get(provider, {}).get("model", "?")


def oracle_failures(test_file: Path) -> set[str]:
    """Run the generated tests against bench/oracle (seeded bug fixed); return failing test keys."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(ORACLE_DIR, root, dirs_exist_ok=True)
        shutil.copy(test_file, root / test_file.name)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                test_file.name,
                "-q",
                "--tb=no",
                "-rf",
                "-p",
                "no:cacheprovider",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    names = re.findall(r"^FAILED \S+::(\S+)", proc.stdout, flags=re.MULTILINE)
    return {pipeline.test_key(n) for n in names}


def run_one(module: str, expected: str, verbose: bool) -> dict:
    started = time.monotonic()
    sink = io.StringIO()
    record: dict = {"module": module, "expected_bug": expected}
    try:
        with contextlib.redirect_stdout(sys.stdout if verbose else sink):
            report = pipeline.test(Path(module), lambda *_: True)
    except (ProviderError, RuntimeError) as exc:
        record |= {
            "status": "error",
            "error": f"{type(exc).__name__}: {pipeline.redact(str(exc))[:200]}",
        }
        record["elapsed_s"] = round(time.monotonic() - started, 1)
        return record
    test_file = Path(report.test_file)
    keep = RUNS_DIR / f"{Path(module).stem}-{time.strftime('%H%M%S')}.py"
    keep.write_text(test_file.read_text(encoding="utf-8"), encoding="utf-8")
    # The first draft too, so a miss can be traced to WRITE or to FIX (v6 grades run 3 could not be).
    first = keep.with_name(keep.stem + "-first.py")
    first.write_text(report.first_draft, encoding="utf-8")
    still_failing = oracle_failures(test_file)
    # A reported source bug is real when its test passes once the seeded bug is fixed.
    true_pos = [b["test"] for b in report.source_bugs if b["test"] not in still_failing]
    false_pos = [b["test"] for b in report.source_bugs if b["test"] in still_failing]
    found = bool(true_pos)
    record["true_positives"] = true_pos
    record["kept_test_file"] = keep.as_posix()
    record["kept_first_draft"] = first.as_posix()
    record |= {
        "status": "success"
        if found and not false_pos
        else ("partial" if found else "missed"),
        "found_seeded_bug": found,
        "false_positives": false_pos,
        "spec_gaps": [g["test"] for g in report.spec_gaps],
        "needs_review": [n["test"] for n in report.needs_review],
        "passed": report.passed,
        "failed": report.failed,
        "fix_rounds": report.fix_rounds,
        "agent_runs": report.stats.agent_runs,
        "sdk_refusals": report.stats.refusals,
        "rate_limits": report.stats.rate_limits,
        "llm_calls": report.stats.llm_calls,
        "tokens": report.stats.tokens,
        "elapsed_s": round(report.elapsed_s, 1),
    }
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3, help="runs per example")
    parser.add_argument(
        "--only", choices=sorted(GROUND_TRUTH), help="bench a single example"
    )
    parser.add_argument("--verbose", action="store_true", help="show pipeline output")
    parser.add_argument(
        "--label", default="", help="version tag stored with each result"
    )
    args = parser.parse_args()
    logging.disable(logging.INFO)

    provider, model = provider_and_model()
    RESULTS.parent.mkdir(exist_ok=True)
    RUNS_DIR.mkdir(exist_ok=True)
    modules = [args.only] if args.only else list(GROUND_TRUTH)
    rows = []
    for module in modules:
        for i in range(1, args.runs + 1):
            print(
                f"[{provider}/{model}] {module} run {i}/{args.runs} ...",
                end=" ",
                flush=True,
            )
            record = run_one(module, GROUND_TRUTH[module], args.verbose)
            record |= {
                "provider": provider,
                "model": model,
                "label": args.label,
                "run": i,
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            with RESULTS.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            rows.append(record)
            extra = (
                record.get("error")
                or f"FP={record['false_positives']} gaps={len(record['spec_gaps'])}"
            )
            print(f"{record['status'].upper()} ({record['elapsed_s']}s) {extra}")

    print(
        "\n| module | runs | success | found bug | false positives | avg agent runs | avg tokens | avg time |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for module in modules:
        rs = [r for r in rows if r["module"] == module]
        ok = [r for r in rs if r["status"] != "error"]
        n = len(rs)

        def avg(key: str, rows: list = ok) -> str:
            return f"{sum(r[key] for r in rows) / len(rows):.0f}" if rows else "-"

        print(
            f"| {module} | {n} | {sum(r['status'] == 'success' for r in rs)}/{n} "
            f"| {sum(r.get('found_seeded_bug', False) for r in rs)}/{n} "
            f"| {sum(len(r.get('false_positives', [])) for r in rs)} "
            f"| {avg('agent_runs')} | {avg('tokens')} | {avg('elapsed_s')}s |"
        )
    print(f"\nprovider/model: {provider}/{model}; raw results appended to {RESULTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
