"""Typer CLI entrypoint for Minion Sentinel."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from minion_sentinel.runtime_runner import AuditOptions, run_audit
from minion_sentinel.scanner import (
    check_openminion_sdk_usage,
    list_repo_files,
    read_git_diff,
    scan_repo_secrets,
)

app = typer.Typer(
    name="minion-sentinel",
    help="OpenMinion 0.1 Release & PR Sentinel for Cortensor Hackathon #5.",
    no_args_is_help=True,
)
console = Console()


@app.command("scan-local")
def scan_local(
    repo_path: Path = typer.Argument(..., help="Target repository path to inspect offline."),
    base_ref: str = typer.Option("HEAD", help="Git base ref for diff inspection."),
    json_out: bool = typer.Option(False, "--json", help="Emit raw JSON instead of Rich tables."),
) -> None:
    """Run deterministic local checks without invoking an LLM provider."""
    payload = {
        "tree": list_repo_files(repo_path),
        "diff": read_git_diff(repo_path, base_ref=base_ref),
        "secrets": scan_repo_secrets(repo_path),
        "sdk": check_openminion_sdk_usage(repo_path),
    }
    if json_out:
        typer.echo(json.dumps(payload, indent=2))
        return

    console.print(Panel(f"Local Deterministic Scan: [bold]{payload['tree']['repo_name']}[/bold]"))
    console.print(f"Files: {payload['tree']['file_count']} | Secret hits: {payload['secrets']['secret_hits']}")
    console.print(
        f"OpenMinion public imports: {len(payload['sdk']['public_imports'])} | "
        f"Internal imports: {len(payload['sdk']['internal_or_unsupported_imports'])}"
    )
    if payload["secrets"]["findings"]:
        for hit in payload["secrets"]["findings"]:
            console.print(
                f"  [red]SECRET[/red] {hit['file_path']}:{hit['line']} "
                f"({hit['pattern']}: {hit['redacted_match']})"
            )
    if payload["sdk"]["internal_or_unsupported_imports"]:
        for imp in payload["sdk"]["internal_or_unsupported_imports"]:
            console.print(
                f"  [yellow]SDK[/yellow] {imp['file_path']}:{imp['line']} -> {imp['module']}"
            )


@app.command("audit")
def audit(
    repo_path: Path = typer.Argument(..., help="Target repository path to audit."),
    base_ref: str = typer.Option("HEAD", help="Git base ref for diff inspection."),
    config: Optional[Path] = typer.Option(None, "--config", help="Path to OpenMinion agents.json."),
    agent: Optional[str] = typer.Option(None, "--agent", help="Configured OpenMinion agent id."),
    model: Optional[str] = typer.Option(None, "--model", help="Optional override model name."),
    session: Optional[str] = typer.Option(None, "--session", help="Explicit OpenMinion session_id."),
    resume: bool = typer.Option(False, "--resume", help="Resume latest thread on session_id."),
    thread_id: Optional[str] = typer.Option(None, "--thread-id", help="Explicit thread_id to resume."),
    write_report: bool = typer.Option(
        False,
        "--write-report",
        help="Run policy-gated write_audit_report turn to emit RELEASE_AUDIT.md.",
    ),
    approval: str = typer.Option(
        "prompt",
        "--approval",
        help="Approval posture for write_audit_report: prompt, allow_once, deny, or pause.",
    ),
    no_subagent: bool = typer.Option(False, "--no-subagent", help="Skip verifier subagent."),
    no_stream: bool = typer.Option(
        False, "--no-stream", help="Skip APIRuntime.submit_turn() streamed summary."
    ),
    timeout: float = typer.Option(180.0, "--timeout", help="Turn timeout in seconds."),
    json_out: bool = typer.Option(False, "--json", help="Print structured JSON output."),
) -> None:
    """Run a model-backed OpenMinion 0.1 Release & PR audit on repo_path."""
    if approval not in {"prompt", "allow_once", "deny", "pause"}:
        raise typer.BadParameter("--approval must be one of: prompt, allow_once, deny, pause")

    opts = AuditOptions(
        repo_path=repo_path,
        base_ref=base_ref,
        config_path=str(config) if config else None,
        agent_id=agent,
        model=model,
        **({"session_id": session} if session else {}),
        resume=resume,
        thread_id=thread_id,
        write_report=write_report,
        approval_mode=approval,
        verify_with_subagent=not no_subagent,
        stream_executive_summary=not no_stream,
        timeout_seconds=timeout,
    )

    try:
        bundle = run_audit(opts)
    except ProviderError as exc:
        console.print(f"[red]ProviderError[/red] ({exc.code}): {exc.message}")
        raise typer.Exit(code=1) from exc
    except TurnTimeoutError as exc:
        console.print(f"[red]TurnTimeoutError[/red]: {exc}")
        raise typer.Exit(code=3) from exc
    except AgentOutputValidationError as exc:
        console.print(f"[red]AgentOutputValidationError[/red]: {exc}")
        console.print(f"[dim]Raw reply:[/dim] {exc.raw_text}")
        raise typer.Exit(code=2) from exc

    if json_out:
        typer.echo(
            json.dumps(
                {
                    "report": bundle.report.model_dump(mode="json"),
                    "diagnostics": bundle.diagnostics.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return

    color = {"PASS": "green", "NEEDS_CHANGES": "yellow", "BLOCK": "red"}[bundle.report.verdict]
    console.print(
        Panel(
            f"[bold {color}]{bundle.report.verdict}[/bold {color}] — {bundle.report.summary}",
            title=f"Minion Sentinel Audit: {bundle.report.repo_name}",
        )
    )
    if bundle.report.findings:
        table = Table(title="Findings")
        table.add_column("Severity")
        table.add_column("Category")
        table.add_column("File")
        table.add_column("Summary")
        for f in bundle.report.findings:
            table.add_row(f.severity, f.category, f.file_path, f.summary)
        console.print(table)

    console.print(
        f"[cyan]Session:[/cyan] {bundle.diagnostics.session_id} | "
        f"[cyan]Trace:[/cyan] {bundle.diagnostics.trace_id} | "
        f"[cyan]Diagnostics JSON:[/cyan] {bundle.diagnostics_path}"
    )
    if bundle.write_turn_text:
        console.print(f"[magenta]Write Turn:[/magenta] {bundle.write_turn_text}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
