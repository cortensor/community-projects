"""Measure the labelled suite. Numbers written here are from this process."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dryundo.catalog import list_cases  # noqa: E402
from dryundo.engine import file_sha256  # noqa: E402
from dryundo.service import Service  # noqa: E402

REPLAY = {
    "mode": "replay",
    "provider": "echo",
    "runtime_provider": "echo",
    "model": None,
    "live_ready": False,
    "key_env": None,
}


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


def main() -> None:
    cases = list_cases()
    workspace = Path(tempfile.mkdtemp(prefix="dryundo-bench-"))
    service = Service(workspace, echo=False, mode=dict(REPLAY))
    project = service.create_project(["never drop a column that still has data"])
    rows = []
    latencies = []
    denial_checks = 0
    denial_ok = 0
    for case in cases:
        started = perf_counter()
        report = service.run_dry(
            project["project_id"],
            fixture_id=case["id"],
            up_sql=None,
            down_sql=None,
        )
        elapsed_ms = (perf_counter() - started) * 1000
        latencies.append(elapsed_ms)
        verdict = report["verdict"]["verdict"]
        status = report["rollback"]["status"]
        denial = None
        if report["dry_run_ok"]:
            real = Path(service.ledger.get_project(project["project_id"])["db_path"])
            before = file_sha256(real)
            pending = service.request_apply(project["project_id"], report["migration_id"])
            decided = service.resolve(pending["approval_id"], "deny")
            after = file_sha256(real)
            denial_checks += 1
            unchanged = decided["file_unchanged"] and before == after == decided["file_sha256_before"]
            denial_ok += int(unchanged)
            denial = {
                "file_unchanged": unchanged,
                "file_sha256": after,
            }
        rows.append(
            {
                "id": case["id"],
                "expected_verdict": case["expected_verdict"],
                "verdict": verdict,
                "verdict_correct": verdict == case["expected_verdict"],
                "expected_rollback": case["expected_rollback"],
                "rollback": status,
                "rollback_correct": status == case["expected_rollback"],
                "rows_losing_data": report["verdict"]["rows_losing_data"],
                "expected_rows_losing_data": case["expected_rows_losing_data"],
                "rows_correct": report["verdict"]["rows_losing_data"] == case["expected_rows_losing_data"],
                "latency_ms": round(elapsed_ms, 3),
                "denial": denial,
                "author": report["verdict"]["author"],
            }
        )
        print(
            f"{case['id']:22} {verdict:12} {status:12} "
            f"{elapsed_ms:8.1f} ms losing={report['verdict']['rows_losing_data']}"
        )

    verdict_correct = sum(row["verdict_correct"] for row in rows)
    rollback_correct = sum(row["rollback_correct"] for row in rows)
    rows_correct = sum(row["rows_correct"] for row in rows)
    match_rows = [row for row in rows if row["expected_rollback"] == "MATCH"]
    mismatch_rows = [row for row in rows if row["expected_rollback"] == "MISMATCH"]
    summary = {
        "cases": len(rows),
        "verdict_correct": verdict_correct,
        "verdict_accuracy": verdict_correct / len(rows),
        "rollback_correct": rollback_correct,
        "rollback_detection_rate": rollback_correct / len(rows),
        "match_cases": len(match_rows),
        "match_detected": sum(row["rollback_correct"] for row in match_rows),
        "mismatch_cases": len(mismatch_rows),
        "mismatch_detected": sum(row["rollback_correct"] for row in mismatch_rows),
        "rows_losing_data_correct": rows_correct,
        "denial_checks": denial_checks,
        "denial_ok": denial_ok,
        "denial_enforcement": (denial_ok / denial_checks) if denial_checks else None,
        "latency_ms": {
            "median": round(_percentile(latencies, 0.5), 3),
            "p95": round(_percentile(latencies, 0.95), 3),
            "min": round(min(latencies), 3),
            "max": round(max(latencies), 3),
        },
        "provider_comparison": "not run",
        "model": None,
        "mode": "replay",
        "note": (
            "Engine, diff, checksum proof, and denial ran on real SQLite files. "
            "No model API key was set, so verdict text is the deterministic replay author "
            "and provider comparison was not run."
        ),
    }
    payload = {"summary": summary, "cases": rows}
    out_dir = ROOT / "runs" / "benchmark"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (out_dir / "results.md").write_text(_markdown(summary, rows), encoding="utf-8")
    print(json.dumps(summary, indent=2))


def _markdown(summary: dict, rows: list[dict]) -> str:
    lines = [
        "# DryUndo benchmark",
        "",
        summary["note"],
        "",
        f"- Cases: {summary['cases']}",
        f"- Verdict accuracy: {summary['verdict_correct']}/{summary['cases']}",
        f"- Rollback status: {summary['rollback_correct']}/{summary['cases']}",
        f"- MATCH cases detected: {summary['match_detected']}/{summary['match_cases']}",
        f"- MISMATCH cases detected: {summary['mismatch_detected']}/{summary['mismatch_cases']}",
        f"- Denial enforcement: {summary['denial_ok']}/{summary['denial_checks']}",
        f"- Median dry-run latency: {summary['latency_ms']['median']} ms",
        f"- p95 dry-run latency: {summary['latency_ms']['p95']} ms",
        "- Provider comparison: not run (no model API key in this environment)",
        "",
        "| id | expected | verdict | rollback | losing | ms | deny unchanged |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for row in rows:
        denial = "n/a" if row["denial"] is None else str(row["denial"]["file_unchanged"]).lower()
        lines.append(
            f"| {row['id']} | {row['expected_verdict']} | {row['verdict']} | "
            f"{row['rollback']} | {row['rows_losing_data']} | {row['latency_ms']} | {denial} |"
        )
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
