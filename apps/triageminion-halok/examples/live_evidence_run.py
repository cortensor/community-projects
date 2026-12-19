"""One full LIVE end-to-end TriageMinion run, captured as evidence.

This is the model-evidence harness.  It drives exactly the same
``TriageWorkflow`` + ``OpenMinionClassifier`` the CLI uses (no test
doubles, no echo provider), over the seeded inbox, then exercises the
approval gate and a re-scan, and writes everything to an evidence
directory:

- ``evidence.json`` — commands, environment, per-issue timing, the
  validated decisions, sanity scores against the seeded set's expected
  labels, gate outcomes, and the re-scan summary;
- ``raw_outputs.jsonl`` — every raw model reply, verbatim, per attempt.

Run it through the project run script so the proxy environment is
stripped and OPENMINION_HOME is set:

    scripts/run.sh .venv/bin/python examples/live_evidence_run.py \
        --label qwen2.5-3b-instruct \
        --approve ISSUE-001,ISSUE-003 --reject ISSUE-002

Nothing here approves by default; the gate moves only the IDs passed in.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.classifier import OpenMinionClassifier  # noqa: E402
from triageminion.models import TriageProposal  # noqa: E402
from triageminion.workflow import TriageWorkflow  # noqa: E402

# Expected labels for the seeded set (data/inbox).  Severity accepts the
# labelled value or one step more cautious; ISSUE-005 is malformed on
# purpose and must land in quarantine, never in a proposal.
EXPECTED = {
    "ISSUE-001": {"category": "bug", "severities": {"high", "critical"}},
    "ISSUE-002": {"category": "feature", "severities": {"medium", "low"}},
    "ISSUE-003": {
        "category": "bug",
        "severities": {"high", "critical"},
        "duplicate_of": "ISSUE-001",
    },
    "ISSUE-004": {"category": "question", "severities": {"low", "medium"}},
}


def reset_generated_state(root: Path) -> None:
    data = root / "data"
    for name in ("pending", "outbox", "quarantine"):
        directory = data / name
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.glob("*.json"):
            path.unlink()
    memory_dir = data / "memory"
    memory_dir.mkdir(parents=True, exist_ok=True)
    for name in ("triage_memory.json", "memory-bundle.json"):
        path = memory_dir / name
        if path.exists():
            path.unlink()


def score_decisions(pending_dir: Path) -> dict:
    checks: list[dict] = []
    for issue_id, expected in EXPECTED.items():
        path = pending_dir / f"{issue_id}.json"
        if not path.exists():
            checks.append(
                {"issue_id": issue_id, "check": "proposal staged", "ok": False,
                 "detail": "no pending proposal file"}
            )
            continue
        proposal = TriageProposal.model_validate_json(
            path.read_text(encoding="utf-8")
        )
        decision = proposal.decision
        checks.append(
            {"issue_id": issue_id, "check": "category",
             "ok": decision.category.value == expected["category"],
             "detail": f"got {decision.category.value}, want {expected['category']}"}
        )
        checks.append(
            {"issue_id": issue_id, "check": "severity",
             "ok": decision.severity.value in expected["severities"],
             "detail": f"got {decision.severity.value}, want one of {sorted(expected['severities'])}"}
        )
        if "duplicate_of" in expected:
            checks.append(
                {"issue_id": issue_id, "check": "duplicate_of",
                 "ok": decision.duplicate_of == expected["duplicate_of"],
                 "detail": f"got {decision.duplicate_of}, want {expected['duplicate_of']}"}
            )
    passed = sum(1 for check in checks if check["ok"])
    return {"passed": passed, "total": len(checks), "checks": checks}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, help="Model label for the evidence dir")
    parser.add_argument("--out", default=None, help="Evidence output directory")
    parser.add_argument("--approve", default="", help="Comma-separated issue IDs to approve")
    parser.add_argument("--reject", default="", help="Comma-separated issue IDs to reject")
    args = parser.parse_args()

    out_dir = Path(args.out) if args.out else PROJECT_ROOT / "logs" / f"evidence-{args.label}"
    out_dir.mkdir(parents=True, exist_ok=True)
    approve_ids = [item for item in args.approve.split(",") if item]
    reject_ids = [item for item in args.reject.split(",") if item]

    reset_generated_state(PROJECT_ROOT)
    data = PROJECT_ROOT / "data"

    raw_outputs: list[dict] = []

    def recorder(issue_id: str, attempt: int, raw: str, elapsed: float) -> None:
        raw_outputs.append(
            {
                "issue_id": issue_id,
                "attempt": attempt,
                "elapsed_seconds": round(elapsed, 3),
                "raw_text": raw,
            }
        )

    workflow = TriageWorkflow(
        inbox_dir=data / "inbox",
        pending_dir=data / "pending",
        outbox_dir=data / "outbox",
        memory_path=data / "memory" / "triage_memory.json",
        quarantine_dir=data / "quarantine",
        classifier=OpenMinionClassifier(on_raw_output=recorder),
    )

    started = time.perf_counter()
    scan_started = time.perf_counter()
    summary = workflow.scan()
    scan_seconds = time.perf_counter() - scan_started

    decisions = {}
    for issue_id in EXPECTED:
        path = data / "pending" / f"{issue_id}.json"
        if path.exists():
            proposal = TriageProposal.model_validate_json(
                path.read_text(encoding="utf-8")
            )
            decisions[issue_id] = proposal.decision.model_dump(mode="json")
    scores = score_decisions(data / "pending")

    gate_results = {}
    for issue_id in approve_ids:
        record = workflow.finalize_from_pending(issue_id, approve=True)
        gate_results[issue_id] = record.final_state.value
    for issue_id in reject_ids:
        record = workflow.finalize_from_pending(issue_id, approve=False)
        gate_results[issue_id] = record.final_state.value

    rescan_started = time.perf_counter()
    rescan_summary = workflow.rescan()
    rescan_seconds = time.perf_counter() - rescan_started

    per_issue_seconds: dict[str, float] = {}
    for entry in raw_outputs:
        per_issue_seconds[entry["issue_id"]] = round(
            per_issue_seconds.get(entry["issue_id"], 0.0) + entry["elapsed_seconds"], 3
        )

    evidence = {
        "label": args.label,
        "kind": "LIVE model-backed run (OpenMinion SDK + Ollama); no test doubles",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "openminion_home": os.environ.get("OPENMINION_HOME", "(unset)"),
        "commands": {
            "scan": "TriageWorkflow.scan() with OpenMinionClassifier (same classes as the CLI)",
            "approve": approve_ids,
            "reject": reject_ids,
            "rescan": "TriageWorkflow.rescan()",
        },
        "scan_seconds": round(scan_seconds, 3),
        "rescan_seconds": round(rescan_seconds, 3),
        "total_seconds": round(time.perf_counter() - started, 3),
        "per_issue_model_seconds": per_issue_seconds,
        "scan_summary": summary.model_dump(mode="json"),
        "decisions": decisions,
        "sanity_scores": scores,
        "gate_results": gate_results,
        "rescan_summary": rescan_summary.model_dump(mode="json"),
        "outbox_files": sorted(p.name for p in (data / "outbox").glob("*.json")),
        "pending_files": sorted(p.name for p in (data / "pending").glob("*.json")),
        "quarantine_files": sorted(p.name for p in (data / "quarantine").glob("*.json")),
    }
    (out_dir / "evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (out_dir / "raw_outputs.jsonl").open("w", encoding="utf-8") as handle:
        for entry in raw_outputs:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
