"""BlockProof command line."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .report import render_report
from .runner import run_suite


def write_outputs(payload: dict, out: Path, provider_label: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "evidence.json").write_text(json.dumps(payload, indent=2) + "\n")
    (out / "report.html").write_text(render_report(payload, provider_label))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blockproof", description="Deterministic OpenMinion building-block proof harness")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run the suite against an OpenMinion config")
    run.add_argument("--config", required=True, help="Path to .openminion/agents.json")
    run.add_argument("--out", default="blockproof-report")
    run.add_argument("--provider-label", default="configured provider")
    run.add_argument("--timeout", type=float, default=90.0)
    run.add_argument("--task-delay", type=float, default=0.0, help="Seconds between tasks, for provider rate limits")
    run.add_argument("--tasks", default="", help="Comma separated task ids to run a subset, for variance checks")

    echo = sub.add_parser("demo-echo", help="Run with the credential-free echo provider (runtime check, not a model run)")
    echo.add_argument("--out", default="blockproof-report-echo")

    args = parser.parse_args(argv)

    if args.command == "run":
        payload = run_suite(args.config, timeout_seconds=args.timeout, task_delay_seconds=args.task_delay, task_ids=[t.strip() for t in args.tasks.split(',') if t.strip()] or None)
        write_outputs(payload, Path(args.out), args.provider_label)
        s = payload["score"]
        print(f"BlockProof {s['passed']}/{s['total']} passed ({s['percent']}%)")
        for r in payload["results"]:
            print(f"{'PASS' if r['passed'] else 'FAIL'} {r['task_id']}: {r['detail']}")
        ps = payload.get("probe_score", {})
        print(f"SDK probes {ps.get('passed', 0)}/{ps.get('total', 0)} passed")
        print(f"Evidence: {args.out}/evidence.json")
        print(f"Report: {args.out}/report.html")
        return 0 if s["passed"] == s["total"] else 1

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [sys.executable, "-m", "openminion", "config", "init", "--provider", "echo", "--force"],
            cwd=tmp,
            check=False,
            capture_output=True,
            text=True,
        )
        config = Path(tmp) / ".openminion" / "agents.json"
        if not config.exists():
            # Console script fallback for installs without module entry.
            subprocess.run(["openminion", "config", "init", "--provider", "echo", "--force"], cwd=tmp, check=True)
        payload = run_suite(str(config), timeout_seconds=60.0)
    write_outputs(payload, Path(args.out), "echo provider (runtime check, not a model)")
    s = payload["score"]
    print(f"BlockProof echo runtime check {s['passed']}/{s['total']} passed ({s['percent']}%)")
    print("Echo does not call a model. Configure a real provider for a model-backed run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
