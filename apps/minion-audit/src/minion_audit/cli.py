"""Command-line interface for MinionAudit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from minion_audit import __version__
from minion_audit.configs import PRESETS, write_portable_config
from minion_audit.scanner import scan_repository

console = Console()


def _severity_style(severity: str) -> str:
    return {
        "CRITICAL": "bold red",
        "HIGH": "red",
        "MEDIUM": "yellow",
        "LOW": "cyan",
    }.get(severity, "white")


def _cmd_scan(args: argparse.Namespace) -> int:
    report = scan_repository(args.target)
    if args.json:
        print(report.model_dump_json(indent=2))
        return 0

    console.print(
        Panel.fit(
            f"[bold]MinionAudit Deterministic Scan[/bold]  •  target=[cyan]{report.target}[/cyan]\n"
            f"Files: {report.files_scanned} ({report.python_files_scanned} Python, {report.config_files_scanned} config)  •  "
            f"Readiness: [bold]{report.readiness_score}/100[/bold]\n"
            f"CRITICAL={report.severity_counts.get('CRITICAL', 0)}  "
            f"HIGH={report.severity_counts.get('HIGH', 0)}  "
            f"MEDIUM={report.severity_counts.get('MEDIUM', 0)}  "
            f"LOW={report.severity_counts.get('LOW', 0)}",
            border_style="cyan",
        )
    )
    if not report.findings:
        console.print("[green]No policy, secret, or OpenMinion SDK issues found.[/green]")
        return 0

    table = Table(show_header=True, header_style="bold")
    table.add_column("Rule", width=7)
    table.add_column("Severity", width=10)
    table.add_column("Location", width=30)
    table.add_column("Finding")
    for f in report.findings:
        table.add_row(
            f.rule_id,
            f"[{_severity_style(f.severity)}]{f.severity}[/]",
            f"{f.file_path}:{f.line}",
            f.title,
        )
    console.print(table)
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    from openminion import ProviderError, TurnTimeoutError
    from minion_audit.agent_runner import run_openminion_audit

    def _progress(msg: str) -> None:
        if not args.json:
            console.print(f"  [dim]▸ {msg}[/dim]")

    try:
        outcome = run_openminion_audit(
            args.target,
            config_path=args.config,
            agent_id=args.agent,
            session_id=args.session_id,
            report_path=args.report,
            approve_write=args.approve_write,
            verify_with_subagent=args.verify_subagent,
            follow_up_prompt=args.follow_up,
            export_memory_path=args.export_memory,
            on_progress=_progress,
            timeout_seconds=args.timeout,
        )
    except ProviderError as exc:
        console.print(f"[bold red]OpenMinion ProviderError:[/bold red] {exc}")
        return 2
    except TurnTimeoutError as exc:
        console.print(f"[bold red]OpenMinion TurnTimeoutError:[/bold red] {exc}")
        return 3

    if args.json:
        payload = {
            "target": outcome.scan_report.target,
            "readiness_score": outcome.scan_report.readiness_score,
            "verdict": outcome.verdict.model_dump(),
            "session_id": outcome.session_id,
            "run_id": outcome.run_id,
            "run_state": outcome.run_state,
            "provider": outcome.provider,
            "model": outcome.model,
            "tool_execution_count": outcome.tool_execution_count,
            "tool_verified": outcome.tool_verified,
            "stream_event_count": outcome.stream_event_count,
            "approval_events": outcome.approval_events,
            "report_written_path": outcome.report_written_path,
            "verification": outcome.verification.model_dump() if outcome.verification else None,
            "follow_up_text": outcome.follow_up_text,
            "memory_bundle_path": outcome.memory_bundle_path,
            "used_output_recovery": outcome.used_output_recovery,
        }
        print(json.dumps(payload, indent=2))
        return 0

    verdict_color = {"PASS": "green", "WARN": "yellow", "BLOCK": "red"}.get(
        outcome.verdict.release_verdict, "white"
    )
    console.print(
        Panel.fit(
            f"[bold]Release Verdict:[/bold] [{verdict_color} bold]{outcome.verdict.release_verdict}[/]\n"
            f"[bold]Provider / Model:[/bold] {outcome.provider or 'n/a'} / {outcome.model or 'n/a'}\n"
            f"[bold]Session / State:[/bold] {outcome.session_id} ({outcome.run_state})\n"
            f"[bold]Tools Executed:[/bold] {outcome.tool_execution_count} (verified={outcome.tool_verified})  •  "
            f"Stream events: {outcome.stream_event_count}\n"
            f"[bold]Summary:[/bold] {outcome.verdict.risk_summary}\n"
            f"[bold]Cortensor Readiness:[/bold] {outcome.verdict.cortensor_readiness_note}",
            title="MinionAudit — OpenMinion 0.1.26 Agent Verdict",
            border_style=verdict_color,
        )
    )

    if outcome.verdict.top_remediations:
        rem_table = Table(title="Prioritized Remediations", show_header=True)
        rem_table.add_column("#", width=3)
        rem_table.add_column("Rule", width=7)
        rem_table.add_column("File", width=26)
        rem_table.add_column("Action")
        for r in outcome.verdict.top_remediations:
            rem_table.add_row(str(r.priority), r.rule_id, r.file_path, r.action)
        console.print(rem_table)

    if outcome.verification is not None:
        console.print(
            Panel.fit(
                f"Confirmed: {', '.join(outcome.verification.confirmed_rule_ids) or 'none'}\n"
                f"Suspected false positives: {', '.join(outcome.verification.suspected_false_positives) or 'none'}\n"
                f"Note: {outcome.verification.verification_note}",
                title="Bounded Subagent Cross-Check (policy-verifier)",
                border_style="magenta",
            )
        )

    if outcome.approval_events:
        for ev in outcome.approval_events:
            style = "green" if ev["decision"] == "ALLOW" else "yellow"
            console.print(
                f"[{style}]Approval Gate:[/] tool={ev['tool_name']} "
                f"id={ev['approval_id']} decision={ev['decision']}"
            )
    if outcome.report_written_path:
        console.print(f"[green]Markdown report written:[/green] {Path(outcome.report_written_path).name}")
    elif args.report:
        console.print("[yellow]Report NOT written (blocked by OpenMinion policy approval_callback).[/yellow]")

    if outcome.follow_up_text:
        console.print(
            Panel.fit(
                outcome.follow_up_text.strip(),
                title="Session Follow-Up (resume=True)",
                border_style="blue",
            )
        )
    if outcome.memory_bundle_path:
        console.print(f"[cyan]MemoryBundle exported:[/cyan] {Path(outcome.memory_bundle_path).name}")
    return 0


def _cmd_probe(args: argparse.Namespace) -> int:
    from minion_audit.probe import run_sdk_probe

    report = run_sdk_probe(include_runtime_boot=not args.fast)
    if args.json:
        print(report.model_dump_json(indent=2))
        return 0

    console.print(
        Panel.fit(
            f"[bold]OpenMinion SDK Probe[/bold]  •  openminion==[cyan]{report.openminion_version}[/cyan]  •  "
            f"Python {report.python_version} ({report.platform})",
            border_style="cyan",
        )
    )
    table = Table(show_header=True, header_style="bold")
    table.add_column("ID", width=10)
    table.add_column("Building Block", width=44)
    table.add_column("Status", width=16)
    table.add_column("Observation")
    status_styles = {
        "PASS": "green",
        "BUG_REPRODUCED": "bold yellow",
        "WARN": "yellow",
        "ERROR": "bold red",
    }
    for chk in report.checks:
        table.add_row(
            chk.check_id,
            chk.building_block,
            f"[{status_styles.get(chk.status, 'white')}]{chk.status}[/]",
            chk.detail,
        )
    console.print(table)
    return 0


def _cmd_init_config(args: argparse.Namespace) -> int:
    dest = write_portable_config(
        args.out,
        args.provider,
        model=args.model,
        base_url=args.base_url,
        agent_id=args.agent_id,
    )
    console.print(
        f"[green]Wrote portable OpenMinion config:[/green] {dest} "
        f"(preset={args.provider}, agent_id={args.agent_id})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minion-audit",
        description="Evidence-gated OpenMinion 0.1 SDK auditor for agent repos and Cortensor configs.",
    )
    parser.add_argument("--version", action="version", version=f"minion-audit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run deterministic offline AST & config audit (no model required).")
    p_scan.add_argument("target", help="Path to repository directory or file to scan.")
    p_scan.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_scan.set_defaults(func=_cmd_scan)

    p_audit = sub.add_parser("audit", help="Run full model-backed OpenMinion 0.1.26 Agent audit workflow.")
    p_audit.add_argument("target", help="Path to repository directory to audit.")
    p_audit.add_argument("--config", required=True, help="Path to OpenMinion agents.json.")
    p_audit.add_argument("--agent", default=None, help="Configured agent_id inside agents.json.")
    p_audit.add_argument("--session-id", default="minion-audit-session", help="Session ID for durable continuity.")
    p_audit.add_argument("--report", default=None, help="Output Markdown report path (triggers policy-gated WRITE_SAFE tool).")
    p_audit.add_argument("--approve-write", action="store_true", help="Approve write_audit_report in OpenMinion approval_callback (default: deny).")
    p_audit.add_argument("--verify-subagent", action="store_true", help="Spawn a bounded read-only subagent to cross-check findings.")
    p_audit.add_argument("--follow-up", default=None, help="Optional second-turn question executed with resume=True.")
    p_audit.add_argument("--export-memory", default=None, help="Optional path to export a portable MemoryBundle JSON snapshot.")
    p_audit.add_argument("--timeout", type=float, default=120.0, help="Per-turn timeout in seconds.")
    p_audit.add_argument("--json", action="store_true", help="Emit machine-readable JSON receipt.")
    p_audit.set_defaults(func=_cmd_audit)

    p_probe = sub.add_parser("probe", help="Verify OpenMinion 0.1.x building blocks and reproduce documented SDK findings.")
    p_probe.add_argument("--fast", action="store_true", help="Skip APIRuntime bootstrap checks.")
    p_probe.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_probe.set_defaults(func=_cmd_probe)

    p_cfg = sub.add_parser("init-config", help="Generate a portable, secret-free OpenMinion agents.json.")
    p_cfg.add_argument("--provider", choices=sorted(PRESETS), required=True, help="Provider preset.")
    p_cfg.add_argument("--out", default="agents.json", help="Destination path.")
    p_cfg.add_argument("--model", default=None, help="Override default model ID.")
    p_cfg.add_argument("--base-url", default=None, help="Override endpoint base URL.")
    p_cfg.add_argument("--agent-id", default="auditor", help="Agent profile ID.")
    p_cfg.set_defaults(func=_cmd_init_config)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
