"""DriftGuard CLI entrypoint (TUI dashboard, demo, audit, and building blocks)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from rich.console import Console

from driftguard.agents.coordinator import AuditOptions, run_audit
from driftguard.agents.provider_factory import load_local_dotenv
from driftguard.cli.formatter import render_audit_report, render_blocks_table
from driftguard.cli.tui_data import BUILDING_BLOCKS, DEMO_FIXTURE_PATH


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="driftguard",
        description="Audit Markdown docs against live CLI help, AST exports, and repo paths.",
    )
    sub = parser.add_subparsers(dest="command", required=False)

    sub.add_parser("tui", help="Launch interactive full-screen DriftGuard terminal UI")
    sub.add_parser("blocks", help="Print the 10 OpenMinion 0.1.26 building blocks exercised")

    for cmd_name in ("demo", "audit"):
        cmd = sub.add_parser(
            cmd_name,
            help="Run offline/live audit on sample fixture" if cmd_name == "demo" else "Audit a target repository",
        )
        if cmd_name == "audit":
            cmd.add_argument("repo_path", help="Path to local target repository")
        cmd.add_argument("--docs", default="docs", help="Relative docs path inside repository")
        cmd.add_argument(
            "--cli-binaries",
            default="samplecli" if cmd_name == "demo" else "openminion",
            help="Comma-separated CLI binary names to extract",
        )
        cmd.add_argument(
            "--module",
            default="samplecli" if cmd_name == "demo" else "openminion",
            help="Python module entrypoint for `python -m <module> ... --help`",
        )
        cmd.add_argument("--session-id", default="driftguard-demo" if cmd_name == "demo" else "driftguard-audit")
        cmd.add_argument("--resume", action="store_true", help="Resume previous OpenMinion session")
        cmd.add_argument("--provider", default=None, help="gemini|openai|openrouter|anthropic|groq|ollama|cortensor")
        cmd.add_argument("--model", default=None, help="Optional model override")
        cmd.add_argument("--approval", choices=("pause", "allow_once", "deny"), default="allow_once")
        cmd.add_argument("--offline", action="store_true", help="Run deterministic tools without external LLM calls")
        cmd.add_argument("--output-dir", default=".driftguard/out", help="Directory for audit artifacts")
    return parser


def _build_console() -> Console:
    is_tty = sys.stdout.isatty()
    return Console(highlight=False, width=None if is_tty else 96, safe_box=True)


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    load_local_dotenv()
    args = _build_parser().parse_args(argv)

    if args.command in (None, "tui"):
        from driftguard.cli.tui_app import DriftGuardTui

        DriftGuardTui().run()
        return 0

    console = _build_console()
    if args.command == "blocks":
        render_blocks_table(BUILDING_BLOCKS, console)
        return 0

    provider = args.provider or os.environ.get("DRIFTGUARD_PROVIDER", "").strip() or "gemini"
    model = args.model or os.environ.get("DRIFTGUARD_MODEL", "").strip() or None
    repo_path = str(DEMO_FIXTURE_PATH if args.command == "demo" else Path(args.repo_path).resolve())
    options = AuditOptions(
        repo_path=repo_path,
        docs_rel_path=args.docs,
        cli_binaries=args.cli_binaries,
        module_name=args.module,
        session_id=args.session_id,
        resume=args.resume,
        provider=provider,
        model=model,
        approval_mode=args.approval,
        offline=args.offline,
        output_dir=args.output_dir,
    )
    if sys.stdout.isatty():
        with console.status(
            "[bold white]Running DriftGuard audit...[/] [dim](scanning docs & verifying real code)[/]",
            spinner="line",
        ):
            report, trace = run_audit(options)
    else:
        report, trace = run_audit(options)

    render_audit_report(report, trace, options.output_dir, options.approval_mode, console)
    if trace.errors:
        console.print(f"[dim]Warnings/Errors: {'; '.join(trace.errors)}[/]")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
