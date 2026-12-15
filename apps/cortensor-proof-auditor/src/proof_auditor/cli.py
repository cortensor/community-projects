"""CLI entry point for Cortensor Proof Auditor (OpenMinion 0.1.27)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from proof_auditor.agent import (
    AuditExecutionBundle,
    probe_building_blocks,
    run_proof_audit,
)
from proof_auditor.rules import scan_workspace


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proof-auditor",
        description="Cortensor Proof Auditor powered by OpenMinion 0.1.27",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run deterministic offline workspace scan")
    p_scan.add_argument("target", help="Workspace directory to scan")
    p_scan.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    p_scan.add_argument("--output", help="Optional path to write Markdown or JSON report")

    p_probe = sub.add_parser(
        "probe", help="Probe OpenMinion 0.1.27 runtime building blocks & diagnostics"
    )
    p_probe.add_argument("--provider", default="ollama", help="Provider name (default: ollama)")
    p_probe.add_argument("--model", default="qwen2.5:1.5b", help="Model name")
    p_probe.add_argument("--base-url", default=None, help="Optional provider base URL override")
    p_probe.add_argument("--state-dir", default=None, help="Optional isolated OpenMinion state dir")
    p_probe.add_argument("--output", help="Optional path to save probe JSON")

    p_run = sub.add_parser(
        "run", help="Run full OpenMinion 0.1.27 Agent audit with tool calls & session"
    )
    p_run.add_argument("target", help="Workspace directory to audit")
    p_run.add_argument("--provider", default="ollama", help="Provider name (default: ollama)")
    p_run.add_argument("--model", default="qwen2.5:1.5b", help="Model name")
    p_run.add_argument("--base-url", default=None, help="Optional provider base URL override")
    p_run.add_argument("--session-id", default="proof-audit-default", help="Durable session ID")
    p_run.add_argument("--state-dir", default=None, help="Optional isolated OpenMinion state dir")
    p_run.add_argument("--approve-writes", action="store_true", help="Approve dangerous write tools")
    p_run.add_argument("--timeout", type=float, default=120.0, help="Agent turn timeout (seconds)")
    p_run.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    p_run.add_argument("--output", help="Optional path to write audit report")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        resolved = Path(args.target).expanduser().resolve()
        scorecard = scan_workspace(resolved)
        bundle = AuditExecutionBundle(
            target_path=str(resolved),
            provider="deterministic",
            model="rules-v1",
            session_id="offline",
            scorecard=scorecard,
        )
        rendered = (
            json.dumps(scorecard.to_dict(), indent=2, ensure_ascii=False)
            if args.as_json
            else bundle.to_markdown()
        )
        if args.output:
            Path(args.output).write_text(rendered, encoding="utf-8")
        print(rendered)
        return 0 if scorecard.verdict != "FAIL" else 2

    if args.command == "probe":
        report = probe_building_blocks(
            provider=args.provider,
            model=args.model,
            base_url=args.base_url,
            state_dir=args.state_dir,
        )
        rendered = json.dumps(report, indent=2, ensure_ascii=False, default=str)
        if args.output:
            Path(args.output).write_text(rendered, encoding="utf-8")
        print(rendered)
        return 0

    if args.command == "run":
        bundle = run_proof_audit(
            args.target,
            provider=args.provider,
            model=args.model,
            base_url=args.base_url,
            session_id=args.session_id,
            approve_writes=args.approve_writes,
            state_dir=args.state_dir,
            timeout_seconds=args.timeout,
        )
        rendered = (
            json.dumps(bundle.to_dict(), indent=2, ensure_ascii=False, default=str)
            if args.as_json
            else bundle.to_markdown()
        )
        if args.output:
            Path(args.output).write_text(rendered, encoding="utf-8")
        print(rendered)
        return 0 if bundle.scorecard.verdict != "FAIL" else 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
