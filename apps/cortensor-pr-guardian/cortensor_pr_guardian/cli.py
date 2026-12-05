"""CLI entry point for Cortensor PR Guardian."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import run_guardian_audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortensor-pr-guardian",
        description="Audit any Cortensor / OpenMinion 0.1.x project for Hackathon & PR readiness.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="Run an OpenMinion-powered PR readiness audit")
    audit.add_argument("repo_path", nargs="?", default=".", help="Path to target project folder")
    audit.add_argument("--config", dest="config_path", default=None, help="Path to OpenMinion agents.json config")
    audit.add_argument("--session-id", default="pr-guardian-demo", help="Persistent OpenMinion session ID")
    audit.add_argument("--write-report", action="store_true", help="Ask the agent to write READINESS_REPORT.md")
    audit.add_argument(
        "--auto-approve-writes",
        action="store_true",
        help="Automatically approve write-scoped OpenMinion tools (for scripted demos/CI)",
    )
    audit.add_argument("--prompt", default=None, help="Custom follow-up prompt (reuses --session-id)")
    audit.add_argument("--diagnostics", action="store_true", help="Print OpenMinion APIRuntime diagnostics JSON")
    audit.add_argument("--timeout", type=float, default=90.0, help="Turn timeout in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "audit":
        target = str(Path(args.repo_path).expanduser().resolve())
        if args.prompt:
            prompt = args.prompt
        else:
            prompt = (
                f"Audit the Cortensor/OpenMinion project at `{target}` for Hackathon #5 PR readiness. "
                "Check repo structure, secret hygiene, OpenMinion SDK usage, and offline test health."
            )
            if args.write_report:
                prompt += " Then write a concise `READINESS_REPORT.md` inside that folder."

        output = run_guardian_audit(
            prompt,
            repo_path=target,
            config_path=args.config_path,
            session_id=args.session_id,
            timeout_seconds=args.timeout,
            auto_approve_writes=args.auto_approve_writes,
            include_diagnostics=args.diagnostics,
        )

        print(output.text)
        print(f"\n[session_id={output.session_id} | run_id={output.run_id} | state={output.run_state}]")
        if output.approvals:
            print("Approval decisions:")
            for entry in output.approvals:
                print(f"  - {entry.tool_name}: {entry.decision} ({entry.reason})")
        if args.diagnostics:
            print("\nOpenMinion Runtime Diagnostics:")
            print(json.dumps(output.diagnostics, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
