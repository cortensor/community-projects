"""CLI entry point for EnvLock Minion."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from envlock_minion.agent import run_envlock_audit
from envlock_minion.scanner import build_remediation_plan, scan_repository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="envlock-minion",
        description="Local-first .env secret-leak and config-drift audit agent powered by OpenMinion 0.1",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run deterministic offline scan + remediation plan (no LLM call)")
    p_scan.add_argument("repo_path", help="Path to target repository directory")

    p_audit = sub.add_parser("audit", help="Run real model-backed OpenMinion Agent audit")
    p_audit.add_argument("repo_path", help="Path to target repository directory")
    p_audit.add_argument("--apply", action="store_true", help="Approve WRITE_SAFE remediation via approval_callback")
    p_audit.add_argument("--agent", default=None, help="Configured OpenMinion agent_id (optional)")
    p_audit.add_argument("--model", default=None, help="Model override (e.g. qwen2.5:1.5b)")
    p_audit.add_argument("--session", default=None, help="Explicit OpenMinion session_id")
    p_audit.add_argument("--timeout", type=float, default=180.0, help="Turn timeout in seconds")
    p_audit.add_argument("--check-sessions", action="store_true", help="Verify session continuity vs isolated session")
    p_audit.add_argument("--save-evidence", default=None, help="Write JSON evidence bundle to path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "scan":
        payload = {
            "scan": scan_repository(args.repo_path),
            "plan": build_remediation_plan(args.repo_path),
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "audit":
        evidence = run_envlock_audit(
            args.repo_path,
            apply=args.apply,
            agent_id=args.agent,
            model=args.model,
            session_id=args.session,
            timeout_seconds=args.timeout,
            check_sessions=args.check_sessions,
        )
        data = asdict(evidence)
        if args.save_evidence:
            out = Path(args.save_evidence)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(data, indent=2))
        return 1 if evidence.error else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
