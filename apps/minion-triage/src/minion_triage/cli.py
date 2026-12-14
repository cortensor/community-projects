"""Typer CLI entrypoint for MinionTriage."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
import httpx
from openminion import (
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    __version__ as OPENMINION_VERSION,
)
from rich.console import Console
from rich.table import Table
import typer

from .renderer import DEMO_MODE_BANNER, print_rich_report, save_report_artifacts
from .runtime_config import PROVIDER_SPECS, has_real_api_key, resolve_provider_spec
from .workflow import MinionTriageWorkflow, WorkflowOptions

app = typer.Typer(
    name="minion-triage",
    help="GitHub Issue Triage, Reproduction & Minimal Test-Stub Agent on OpenMinion 0.1",
    no_args_is_help=True,
)
console = Console()


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@app.command("run")
def run_command(
    issue: str = typer.Argument(
        ...,
        help="GitHub issue URL (https://github.com/owner/repo/issues/N) or path to local bug JSON",
    ),
    repo: Path = typer.Option(
        Path("fixtures/sample-repo"),
        "--repo",
        "-r",
        help="Target repository directory used to verify referenced files and symbols",
    ),
    output_dir: Path = typer.Option(
        Path("output"),
        "--output-dir",
        "-o",
        help="Directory for generated Markdown report, JSON telemetry, and approved stubs",
    ),
    provider: str = typer.Option(
        "auto",
        "--provider",
        "-p",
        help="Model backend: auto, cortensor-portal, cortensor-router, gemini, openrouter, openai, ollama, local-replay",
    ),
    model: Optional[str] = typer.Option(
        None,
        "--model",
        "-m",
        help="Optional model override for the selected provider",
    ),
    base_url: Optional[str] = typer.Option(
        None,
        "--base-url",
        help="Optional base URL override",
    ),
    approve_write: bool = typer.Option(
        False,
        "--approve-write",
        help="Allow OpenMinion ActionPolicy once (allow_once) to persist the generated test stub to disk",
    ),
    timeout: float = typer.Option(
        120.0,
        "--timeout",
        help="Per-turn timeout in seconds",
    ),
    markdown_out: Optional[Path] = typer.Option(
        None,
        "--markdown-out",
        help="Optional custom path for the generated Markdown triage report",
    ),
    telemetry_out: Optional[Path] = typer.Option(
        None,
        "--telemetry-out",
        help="Optional custom path for the JSON telemetry file",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Show OpenMinion/Alembic/HTTPX INFO logs during execution",
    ),
) -> None:
    """Triage a GitHub issue or local bug JSON and generate a verified reproduction plan + test stub."""
    load_dotenv()

    if not verbose:
        for noisy in ("openminion", "alembic", "httpx", "httpcore"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

    requested_auto = (provider or "").strip().lower() == "auto"
    try:
        spec = resolve_provider_spec(provider)
    except ValueError as exc:
        console.print(f"[bold red]Invalid provider:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    if requested_auto and spec.name == "local-replay":
        console.print(
            "[bold yellow]WARNING:[/bold yellow] No live model API key found in environment for "
            "[cyan]--provider auto[/cyan]; falling back to [bold yellow]local-replay[/bold yellow]."
        )
    if spec.name == "local-replay":
        console.print(
            "[bold yellow]============================================================================[/bold yellow]\n"
            f"[bold yellow]{DEMO_MODE_BANNER}[/bold yellow]\n"
            "[bold yellow]============================================================================[/bold yellow]"
        )

    if spec.requires_key and not has_real_api_key(spec.api_key_env):
        console.print(
            f"[bold red]Missing API key:[/bold red] provider [cyan]{spec.name}[/cyan] "
            f"requires environment variable [bold]{spec.api_key_env}[/bold].\n"
            "Set it in .env (see .env.example) or pass [cyan]--provider local-replay[/cyan] "
            "for offline OpenMinion 0.1 verification."
        )
        raise typer.Exit(code=2)

    options = WorkflowOptions(
        issue_source=issue,
        repo_root=repo,
        output_dir=output_dir,
        provider=spec.name,
        model=model,
        base_url=base_url,
        approve_write=approve_write,
        timeout_seconds=timeout,
    )

    def _on_stage(stage: str, msg: str) -> None:
        console.print(f"[bold blue][{stage}][/bold blue] {msg}")

    try:
        report = MinionTriageWorkflow(options).run(on_stage=_on_stage)
    except ProviderError as exc:
        console.print(f"[bold red]OpenMinion ProviderError[/bold red] ({exc.code}): {exc.message}")
        raise typer.Exit(code=1) from exc
    except TurnTimeoutError as exc:
        console.print(f"[bold red]OpenMinion TurnTimeoutError:[/bold red] {exc}")
        raise typer.Exit(code=3) from exc
    except AgentOutputValidationError as exc:
        console.print(f"[bold red]OpenMinion AgentOutputValidationError:[/bold red] {exc}")
        raise typer.Exit(code=4) from exc
    except (FileNotFoundError, ValueError, httpx.HTTPError) as exc:
        console.print(f"[bold red]Input / Repository Error:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc

    md_path = markdown_out or (output_dir / f"triage-issue-{report.issue.number}.md")
    tel_path = telemetry_out or (output_dir / f"telemetry-issue-{report.issue.number}.json")
    save_report_artifacts(report, markdown_path=md_path, telemetry_path=tel_path)

    print_rich_report(report, console=console)
    console.print(f"\n[bold green]Saved Markdown report:[/bold green] {md_path.resolve()}")
    console.print(f"[bold green]Saved JSON telemetry:[/bold green]  {tel_path.resolve()}")
    if report.stub_written_path:
        console.print(f"[bold green]Persisted test stub:[/bold green]   {report.stub_written_path}")


@app.command("doctor")
def doctor_command() -> None:
    """Inspect OpenMinion 0.1 installation and configured provider credentials."""
    load_dotenv()
    console.print(f"[bold cyan]OpenMinion SDK Version:[/bold cyan] {OPENMINION_VERSION}")
    table = Table(title="Configured Provider Presets")
    table.add_column("Provider", style="cyan")
    table.add_column("Adapter")
    table.add_column("Default Model")
    table.add_column("Env Var")
    table.add_column("Status")

    for spec in PROVIDER_SPECS.values():
        if not spec.requires_key:
            status = "[green]ready (no key required)[/green]"
        elif has_real_api_key(spec.api_key_env):
            status = "[green]configured[/green]"
        elif os.environ.get(spec.api_key_env, "").strip():
            status = "[yellow]placeholder value ignored[/yellow]"
        else:
            status = "[yellow]not set[/yellow]"
        table.add_row(
            spec.name,
            spec.runtime_provider,
            spec.default_model,
            spec.api_key_env or "—",
            status,
        )
    console.print(table)


@app.command("list-fixtures")
def list_fixtures_command() -> None:
    """List bundled real-world bug report fixtures ready for one-command triage."""
    fixtures_dir = _project_root() / "fixtures" / "issues"
    if not fixtures_dir.is_dir():
        fixtures_dir = Path("fixtures/issues")
    table = Table(title="Bundled Bug Report Fixtures")
    table.add_column("Fixture Path", style="cyan")
    table.add_column("Suggested Command")
    for path in sorted(fixtures_dir.glob("*.json")):
        rel = f"fixtures/issues/{path.name}"
        table.add_row(rel, f"minion-triage run {rel} --repo fixtures/sample-repo")
    console.print(table)


if __name__ == "__main__":
    app()
