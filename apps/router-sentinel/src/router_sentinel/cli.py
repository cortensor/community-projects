"""CLI entrypoint for Router Sentinel (OpenMinion 0.1.26)."""

from __future__ import annotations

import argparse
import json
import sys
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .runner import run_endpoint_audit, run_runtime_diagnostics

console = Console()

DEFAULT_HTTP = ["https://b2b-x402-gateway.lushha21.workers.dev/health"]
DEFAULT_MCP = ["https://b2b-x402-gateway.lushha21.workers.dev/mcp"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="router-sentinel",
        description="Local-first OpenMinion 0.1.26 agent for auditing Cortensor routers, Remote MCP servers, and x402 API gateways.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Run a live multi-turn OpenMinion endpoint audit.")
    p_audit.add_argument("--http", action="append", default=[], help="HTTP / x402 endpoint URL to probe (repeatable)")
    p_audit.add_argument("--mcp", action="append", default=[], help="Remote MCP server URL to probe (repeatable)")
    p_audit.add_argument("--router", action="append", default=[], help="Cortensor Router / OpenAI base URL to probe")
    p_audit.add_argument(
        "--provider",
        choices=["auto", "cortensor", "pollinations", "openai", "openrouter", "ollama", "echo"],
        default="auto",
        help="LLM provider backend (defaults to auto -> Cortensor/OpenAI if env set, else zero-key Pollinations)",
    )
    p_audit.add_argument("--model", default=None, help="Optional model name override")
    p_audit.add_argument("--workspace", default="./.router_sentinel_state", help="OpenMinion durable state directory")
    p_audit.add_argument("--output-dir", default="./audit_outputs", help="Directory for Markdown briefs and traces")
    p_audit.add_argument("--no-followup", action="store_true", help="Skip Turn 2 durable session resume")
    p_audit.add_argument("--deny-writes", action="store_true", help="Reject WRITE_SAFE tools via approval_callback")

    p_doc = sub.add_parser("doctor", help="Inspect OpenMinion 0.1.26 runtime posture, capabilities, and tools.")
    p_doc.add_argument("--workspace", default="./.router_sentinel_state")
    p_doc.add_argument(
        "--provider",
        choices=["auto", "cortensor", "pollinations", "openai", "openrouter", "ollama", "echo"],
        default="auto",
    )

    args = parser.parse_args(argv)

    if args.command == "doctor":
        diag = run_runtime_diagnostics(workspace_dir=args.workspace, provider_mode=args.provider)
        console.print(Panel.fit("[bold cyan]Router Sentinel — OpenMinion 0.1.26 Runtime Diagnostics[/bold cyan]"))
        console.print_json(json.dumps(diag, default=str))
        return 0

    http_targets = args.http or DEFAULT_HTTP
    mcp_targets = args.mcp or DEFAULT_MCP
    console.print(
        Panel.fit(
            f"[bold green]Router Sentinel v0.1.0[/bold green] · OpenMinion 0.1.26\n"
            f"HTTP targets: {len(http_targets)} | MCP targets: {len(mcp_targets)} | Routers: {len(args.router)}\n"
            f"Provider mode: [cyan]{args.provider}[/cyan]"
        )
    )

    summary = run_endpoint_audit(
        http_targets=http_targets,
        mcp_targets=mcp_targets,
        router_targets=args.router,
        workspace_dir=args.workspace,
        output_dir=args.output_dir,
        provider_mode=args.provider,
        model_override=args.model,
        allow_writes=not args.deny_writes,
        allow_dangerous=False,
        run_followup_turn=not args.no_followup,
    )

    table = Table(title="OpenMinion Run Summary")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Provider / Model", f"{summary.provider_mode} / {summary.model}")
    table.add_row("Durable Session ID", summary.session_id)
    table.add_row("Turn 1 Run ID / State", f"{summary.turn1_run_id} ({summary.turn1_state})")
    table.add_row("Turn 1 Stats", json.dumps(summary.turn1_stats))
    if summary.turn2_run_id:
        table.add_row("Turn 2 Resume ID / State", f"{summary.turn2_run_id} ({summary.turn2_state})")
        table.add_row("Turn 2 Stats", json.dumps(summary.turn2_stats))
    table.add_row("Policy Approvals", str(len(summary.approvals)))
    table.add_row("SQLite Storage Bytes", str(summary.memory_bundle_summary.get("storage_db_bytes", 0)))
    table.add_row("Output Directory", summary.output_dir)
    console.print(table)

    console.print(Panel(summary.turn1_text or "(empty)", title="Turn 1 — Live Audit Output", border_style="green"))
    if summary.turn2_text:
        console.print(Panel(summary.turn2_text, title="Turn 2 — Resumed Session Remediation Checklist", border_style="cyan"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
