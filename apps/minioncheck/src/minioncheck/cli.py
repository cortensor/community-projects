"""CLI entrypoint for MinionCheck."""

from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from minioncheck.agent import (
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    run_audit,
    run_followup,
)
from minioncheck.models import TriageReport

console = Console()


def _render_report(report: TriageReport) -> None:
    color = {"READY": "green", "NEEDS_FIXES": "yellow", "BLOCKED": "red"}[report.overall_status]
    console.print(
        Panel(
            f"[bold {color}]{report.overall_status}[/bold {color}] — "
            f"Readiness Score: [bold]{report.readiness_score}/100[/bold]\n\n{report.summary}",
            title=f"MinionCheck Audit: {report.repo_name}",
            border_style=color,
        )
    )

    table = Table(title="Findings")
    table.add_column("Category", style="cyan")
    table.add_column("Severity", style="bold")
    table.add_column("Message")
    table.add_column("Recommendation")
    for f in report.findings:
        table.add_row(f.category, f.severity.upper(), f.message, f.recommendation)
    console.print(table)

    if report.recommended_actions:
        console.print("\n[bold]Recommended Actions:[/bold]")
        for idx, action in enumerate(report.recommended_actions, start=1):
            console.print(f"  {idx}. {action}")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="minioncheck",
        description="Audit repositories for Cortensor Hackathon #5 & OpenMinion readiness.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit_cmd = subparsers.add_parser("audit", help="Run a structured readiness audit.")
    audit_cmd.add_argument("repo_path", nargs="?", default=".", help="Path to repository")
    audit_cmd.add_argument("--agent", default=None, help="Configured OpenMinion agent id")
    audit_cmd.add_argument("--session", default="minioncheck-audit", help="Session ID")
    audit_cmd.add_argument("--no-stream", action="store_true", help="Disable streaming progress")
    audit_cmd.add_argument("--deep", action="store_true", help="Run security subagent second pass")
    audit_cmd.add_argument("--json", action="store_true", help="Print raw JSON output")

    ask_cmd = subparsers.add_parser("ask", help="Ask a follow-up question in the same session.")
    ask_cmd.add_argument("question", help="Follow-up question")
    ask_cmd.add_argument("--agent", default=None, help="Configured OpenMinion agent id")
    ask_cmd.add_argument("--session", default="minioncheck-audit", help="Session ID")

    args = parser.parse_args()

    try:
        if args.command == "audit":
            target = str(Path(args.repo_path).resolve())
            console.print(f"[bold]Auditing:[/bold] {target}")
            report = run_audit(
                target,
                agent_id=args.agent,
                session_id=args.session,
                stream=not args.no_stream,
                deep_security=args.deep,
            )
            if args.json:
                print(report.model_dump_json(indent=2))
            else:
                _render_report(report)
            return 0

        answer = run_followup(args.question, agent_id=args.agent, session_id=args.session)
        console.print(Panel(answer, title=f"Session: {args.session}"))
        return 0

    except ProviderError as exc:
        console.print(f"[red]Provider error ({exc.code}):[/red] {exc.message}")
        console.print("Tip: Run `openminion setup --list-providers` and set your API key.")
        return 1
    except TurnTimeoutError as exc:
        console.print(f"[red]Turn timed out:[/red] {exc}")
        return 3
    except AgentOutputValidationError as exc:
        console.print(f"[red]Structured output validation failed:[/red] {exc.raw_text}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
