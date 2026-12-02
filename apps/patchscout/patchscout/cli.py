"""Command-line entry point for PatchScout."""

from __future__ import annotations

import argparse
from pathlib import Path

from .fixture import create_demo_pr_fixture
from .workflow import run_patchscout_workflow


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="patchscout",
        description="Pre-merge PR & dependency risk triage agent built on OpenMinion 0.1 SDK.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    fix = sub.add_parser("demo-fixture", help="Create a reproducible 2-commit risky PR fixture repo.")
    fix.add_argument("--dir", default="/tmp/patchscout-demo-pr", help="Target directory for fixture repo")

    an = sub.add_parser("analyze", help="Run the full 5-stage OpenMinion SDK triage workflow.")
    an.add_argument("--repo", required=True, help="Path to target git repository")
    an.add_argument("--base-ref", default="HEAD~1", help="Git base ref to diff against")
    an.add_argument("--config", default=None, help="Path to OpenMinion agents.json")
    an.add_argument("--agent", default=None, help="Configured agent id")
    an.add_argument("--out", default="examples/live-run", help="Directory for run-trace.json and report.md")
    an.add_argument(
        "--pause-seconds",
        type=float,
        default=0.0,
        help="Optional delay between stages to stay under free-tier provider RPM limits.",
    )

    args = parser.parse_args(argv)

    if args.command == "demo-fixture":
        created = create_demo_pr_fixture(Path(args.dir))
        print(f"Created reproducible PR fixture repo at: {created}")
        return 0

    artifact = run_patchscout_workflow(
        repo_path=Path(args.repo),
        config_path=Path(args.config) if args.config else None,
        agent_id=args.agent,
        base_ref=args.base_ref,
        out_dir=Path(args.out),
        pause_seconds=args.pause_seconds,
    )
    verdict = artifact.triage_report.decision if artifact.triage_report else "NO_STRUCTURED_VERDICT"
    score = artifact.triage_report.risk_score if artifact.triage_report else -1
    print(f"PatchScout complete: decision={verdict} risk_score={score}/100 stages={len(artifact.stages)}")
    print(f"Saved artifacts to {Path(args.out).resolve()}")
    return 0
