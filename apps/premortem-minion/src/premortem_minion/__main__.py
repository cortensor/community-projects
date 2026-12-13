"""CLI entrypoint for PreMortemMinion (`python -m premortem_minion ...` / `premortem ...`)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from premortem_minion.models import PreMortemRunSummary
from premortem_minion.swarm import PreMortemOrchestrator


def _configure_logging(verbose: bool) -> None:
    if not verbose:
        logging.getLogger("openminion").setLevel(logging.WARNING)
        logging.getLogger("alembic").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)


def _render_console_summary(console: Console, summary: PreMortemRunSummary) -> None:
    before = summary.before_evidence
    after = summary.after_verification
    t_sum = summary.telemetry_summary

    console.print(
        Panel.fit(
            f"[bold cyan]PreMortemMinion[/bold cyan]  |  Run [bold]{summary.run_id}[/bold]\n"
            f"OpenMinion SDK [green]{summary.sdk_version}[/green]  •  "
            f"Provider [yellow]{summary.provider}[/yellow]  •  "
            f"Transport [magenta]{summary.transport_mode}[/magenta]\n"
            f"[bold]Scorecard:[/bold] [red]{before.vulnerabilities_found} vulnerabilities exploited[/red] "
            f"-> [green]{after.vulnerabilities_remaining} remaining after patch[/green]",
            title="Chaos Pre-Mortem Complete",
        )
    )

    table = Table(show_header=True, header_style="bold")
    table.add_column("Scenario")
    table.add_column("Endpoint")
    table.add_column("Before Patch")
    table.add_column("After Patch")

    before_map = {r.scenario_id: r for r in before.results}
    after_map = {r.scenario_id: r for r in after.results}
    for scenario in summary.attack_plan.scenarios:
        b = before_map.get(scenario.id)
        a = after_map.get(scenario.id)
        b_txt = f"[red]EXPLOITED {b.status_codes}[/red]" if b and b.vulnerable else "[green]SAFE[/green]"
        a_txt = f"[green]FIXED {a.status_codes}[/green]" if a and not a.vulnerable else "[red]VULNERABLE[/red]"
        table.add_row(scenario.title, f"{scenario.method} {scenario.endpoint}", b_txt, a_txt)

    console.print(table)
    console.print(
        f"[bold]Telemetry:[/bold] tools={t_sum.get('tool_calls', 0)} | "
        f"approvals={t_sum.get('approvals_granted', 0)}/{t_sum.get('approvals_denied', 0)} | "
        f"memory_ops={t_sum.get('memory_ops', 0)} | "
        f"subagent_handoffs={t_sum.get('subagent_handoffs', 0)} | "
        f"sdk_findings={t_sum.get('sdk_friction_findings', 0)}"
    )
    console.print(f"[bold]Report:[/bold]  {summary.report_path}")
    console.print(f"[bold]Dossier:[/bold] {summary.dossier_path}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="premortem",
        description="PreMortemMinion: Adversarial 3-minion chaos engineering swarm on OpenMinion 0.1",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for cmd_name in ("demo", "run"):
        sub = subparsers.add_parser(
            cmd_name,
            help=(
                "Run against isolated copy of built-in PulsePay demo target"
                if cmd_name == "demo"
                else "Run against a specified local Python HTTP target directory"
            ),
        )
        if cmd_name == "run":
            sub.add_argument("--target", type=Path, required=True, help="Target service directory")
        sub.add_argument(
            "--output-dir",
            type=Path,
            default=Path.cwd() / "premortem_output",
            help="Directory to write PREMORTEM_REPORT.md and SDK_STRESS_DOSSIER.json",
        )
        sub.add_argument(
            "--provider",
            default="deterministic",
            choices=["deterministic", "cortensor", "openai", "openrouter", "anthropic", "ollama"],
            help="LLM provider mode (default: deterministic offline OpenMinion harness)",
        )
        sub.add_argument("--model", default=None, help="Optional model override")
        sub.add_argument(
            "--transport",
            default="auto",
            choices=["auto", "http", "in-process"],
            help="Chaos HTTP transport (auto falls back to in-process if loopback socket is blocked)",
        )
        sub.add_argument(
            "--auto-approve-sandbox",
            action="store_true",
            help="Auto-approve allow-listed sandbox chaos/patch tools",
        )
        sub.add_argument(
            "--interactive",
            action="store_true",
            help="Prompt interactively on stdin before dangerous tools run",
        )
        sub.add_argument(
            "--in-place",
            action="store_true",
            help="Patch target directory directly instead of an isolated copy",
        )
        sub.add_argument("--verbose", action="store_true", help="Show OpenMinion runtime logs")

    audit = subparsers.add_parser("audit", help="Display OpenMinion 0.1 SDK building-block findings")
    audit.add_argument("--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    _configure_logging(getattr(args, "verbose", False))
    console = Console()

    if args.command == "audit":
        findings_path = Path(__file__).resolve().parents[2] / "SDK_FINDINGS.md"
        if findings_path.exists():
            console.print(findings_path.read_text(encoding="utf-8"))
        else:
            console.print("SDK_FINDINGS.md not found next to source package; run `premortem demo` to generate SDK_STRESS_DOSSIER.json.")
        return 0

    orchestrator = PreMortemOrchestrator(
        target_dir=getattr(args, "target", None),
        output_dir=args.output_dir,
        provider=args.provider,
        model=args.model,
        transport_mode=args.transport,
        auto_approve_sandbox=args.auto_approve_sandbox,
        interactive=args.interactive,
        in_place=args.in_place,
    )
    summary = orchestrator.run()
    _render_console_summary(console, summary)
    return 0 if summary.after_verification.passed else 1


if __name__ == "__main__":
    sys.exit(main())

