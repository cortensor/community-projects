"""CLI entrypoint for Runbook Sentinel."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .agent import RunbookSentinel
from .analyzers import inspect_openminion_config
from .config_presets import write_agents_config


def _prompt_operator_approval(tool_name: str, args: dict[str, object], approval_id: str) -> bool:
    if not sys.stdin.isatty():
        return False
    print(f"\n[APPROVAL REQUIRED] tool={tool_name} id={approval_id}")
    print(f"  target={args.get('report_filename', 'remediation_report.md')}")
    answer = input("Approve write? [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def _cmd_verify_config(args: argparse.Namespace) -> int:
    finding = inspect_openminion_config(Path(args.config))
    print(json.dumps(finding.model_dump(mode="json"), indent=2))
    return 0 if finding.exists and not finding.warnings else 1


def _cmd_triage(args: argparse.Namespace) -> int:
    repo_path = Path(args.repo).expanduser().resolve()
    with tempfile.TemporaryDirectory(prefix="runbook_sentinel_") as tmp_dir:
        work_root = Path(tmp_dir)
        if args.config:
            config_path = Path(args.config).expanduser().resolve()
        else:
            config_path = write_agents_config(
                work_root / "agents.json",
                provider=args.provider or os.getenv("RUNBOOK_SENTINEL_PROVIDER", "cortensor-portal"),
                model=args.model or os.getenv("RUNBOOK_SENTINEL_MODEL") or None,
                storage_path=work_root / "openminion_state.db",
            )

        def _approval(tool_name: str, tool_args: dict[str, object], approval_id: str) -> bool:
            if args.yes:
                return True
            if args.deny_write:
                return False
            return _prompt_operator_approval(tool_name, tool_args, approval_id)

        with RunbookSentinel(
            config_path=config_path,
            home_root=work_root / "om_home",
            data_root=work_root / "om_data",
            db_path=work_root / "state.db",
        ) as sentinel:
            outcome = sentinel.run_triage(
                repo_path=repo_path,
                ci_log_path=Path(args.ci_log).expanduser().resolve() if args.ci_log else None,
                doc_file=args.doc_file,
                output_dir=Path(args.out).expanduser().resolve() if args.out else None,
                timeout_seconds=args.timeout,
                approval_callback=_approval,
            )

    print(outcome.markdown_report)
    print(f"Write approved: {outcome.write_approved} ({outcome.report_path or 'skipped'})")
    print(f"Memory bundle: {outcome.memory_bundle_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="runbook-sentinel",
        description="Git, CI failure triage, and runbook verification agent on OpenMinion 0.1.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    verify_p = sub.add_parser("verify-config", help="Inspect an OpenMinion agents.json file.")
    verify_p.add_argument("--config", required=True, help="Path to agents.json")
    verify_p.set_defaults(func=_cmd_verify_config)

    triage_p = sub.add_parser("triage", help="Run DevOps triage on a local repository.")
    triage_p.add_argument("--repo", default=".", help="Path to target Git repository")
    triage_p.add_argument("--ci-log", default=None, help="Path to CI/pytest failure log")
    triage_p.add_argument("--doc-file", default="README.md", help="Runbook Markdown file")
    triage_p.add_argument("--config", default=os.getenv("OPENMINION_CONFIG"), help="Explicit agents.json path")
    triage_p.add_argument("--provider", default=None, help="Preset provider id")
    triage_p.add_argument("--model", default=None, help="Override provider model id")
    triage_p.add_argument("--out", default=None, help="Directory for remediation_report.md")
    triage_p.add_argument("--timeout", type=float, default=120.0, help="Turn timeout in seconds")
    triage_p.add_argument("--yes", action="store_true", help="Auto-approve report write tool")
    triage_p.add_argument("--deny-write", action="store_true", help="Deny report write tool")
    triage_p.set_defaults(func=_cmd_triage)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
