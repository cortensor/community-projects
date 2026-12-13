"""Rich Typer CLI for Cortensor Proof-of-Inference Guard."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .agent import PoiGuardService
from .config import PoiGuardConfig
from .mock_router import SCENARIOS, list_scenarios
from .schemas import VerificationRunRecord
from .web import create_app

app = typer.Typer(
    name="cortensor-poi-guard",
    help=(
        "Proof-of-Inference (PoI) Multi-Node Verification & Release-Guard Agent "
        "built on OpenMinion 0.1 SDK + Cortensor Router/Portal."
    ),
    no_args_is_help=True,
)
console = Console()


def _silence_noisy_logs(verbose: bool) -> None:
    if not verbose:
        logging.disable(logging.WARNING)


def _render_run_record(record: VerificationRunRecord) -> None:
    decision_style = {
        "APPROVE_RELEASE": "bold green",
        "HOLD_FOR_REVIEW": "bold yellow",
        "BLOCK_RELEASE": "bold red",
    }.get(record.verdict.decision, "bold white")

    header = (
        f"[{decision_style}]{record.verdict.decision}[/{decision_style}]  "
        f"Release: [cyan]{record.release_id}[/cyan]  |  "
        f"Scenario: [magenta]{record.scenario}[/magenta]  |  "
        f"Consensus: [bold]{record.verdict.consensus_score:.2%}[/bold]  |  "
        f"Promoted: [bold]{record.verdict.release_promoted}[/bold]\n"
        f"[dim]OpenMinion run_id={record.openminion_run_id or 'short-circuited'}  "
        f"state={record.openminion_run_state}  session={record.openminion_session_id}  "
        f"duration={record.duration_ms}ms[/dim]\n\n"
        f"{record.verdict.summary}"
    )
    console.print(Panel(header, title="Cortensor PoI Release-Guard Verdict", border_style="cyan"))

    if record.consensus:
        c = record.consensus
        node_tbl = Table(title="Cortensor Session Samples & Telemetry", show_lines=True)
        node_tbl.add_column("Session", justify="right", style="cyan")
        node_tbl.add_column("Miner Node", style="white")
        node_tbl.add_column("Status")
        node_tbl.add_column("Support Score", justify="right")
        node_tbl.add_column("Latency", justify="right")
        node_tbl.add_column("Tokens (In/Out)", justify="right")
        node_tbl.add_column("Flags")

        for s in c.samples:
            is_outlier = s.miner_id in c.outlier_miners
            support = c.node_scores.get(s.miner_id, 0.0)
            flags: list[str] = []
            if is_outlier:
                flags.append("[red]BYZANTINE OUTLIER[/red]")
            if s.urn_present:
                flags.append("[yellow]URN RETRY[/yellow]")
            if s.failover_used:
                flags.append("[blue]POOL FAILOVER[/blue]")
            if s.miner_id == c.canonical_miner_id and not is_outlier:
                flags.append("[green]CANONICAL[/green]")
            node_tbl.add_row(
                str(s.session_id),
                s.miner_id,
                "[green]ok[/green]" if s.status == "ok" else f"[red]{s.status}[/red]",
                f"{support:.4f}",
                f"{s.latency_ms} ms",
                f"{s.input_tokens}/{s.output_tokens}",
                ", ".join(flags) or "normal",
            )
        console.print(node_tbl)

        t = c.telemetry
        console.print(
            f"[bold]Telemetry:[/bold] P50={t.latency_p50_ms}ms | P95={t.latency_p95_ms}ms | "
            f"Mean={t.latency_mean_ms}ms | Tokens={t.total_input_tokens}+{t.total_output_tokens} | "
            f"Est Cost=${t.total_estimated_cost_usd:.6f} | URN Recoveries={t.urn_recoveries} | "
            f"Failovers={t.failover_events}"
        )

    if record.approval_events:
        pol_tbl = Table(title="OpenMinion action_policy Approval Audit")
        pol_tbl.add_column("Tool")
        pol_tbl.add_column("Decision")
        pol_tbl.add_column("Reason")
        for ev in record.approval_events:
            pol_tbl.add_row(
                ev.tool_name,
                "[green]APPROVED[/green]" if ev.approved else "[red]DENIED[/red]",
                ev.reason,
            )
        console.print(pol_tbl)

    if record.forensic_finding:
        ff = record.forensic_finding
        console.print(
            Panel(
                f"[bold]Severity:[/bold] {ff.severity.upper()}\n"
                f"[bold]Suspected Miners:[/bold] {', '.join(ff.suspected_miners)}\n"
                f"[bold]Root Cause:[/bold] {ff.root_cause}\n"
                f"[bold]Recommended Action:[/bold] {ff.recommended_action}",
                title="Delegated OpenMinion ForensicSubagent Finding (Handoff)",
                border_style="magenta",
            )
        )


@app.command()
def scenarios() -> None:
    """List built-in reproducible Cortensor verification scenarios."""
    tbl = Table(title="Built-in Cortensor PoI Guard Scenarios", show_lines=True)
    tbl.add_column("Scenario ID", style="cyan")
    tbl.add_column("Title", style="bold")
    tbl.add_column("Expected")
    tbl.add_column("Highlights")
    for s in list_scenarios():
        tbl.add_row(
            s.id,
            s.title,
            s.expected_decision,
            "\n".join(f"• {h}" for h in s.highlights),
        )
    console.print(tbl)


@app.command()
def verify(
    scenario: str = typer.Option(
        "healthy_quorum",
        "--scenario",
        "-s",
        help=f"Scenario ID ({', '.join(SCENARIOS.keys())})",
    ),
    prompt: Optional[str] = typer.Option(None, "--prompt", "-p", help="Custom prompt to verify"),
    release_id: Optional[str] = typer.Option(None, "--release-id", "-r", help="Release identifier"),
    mode: str = typer.Option("demo", "--mode", "-m", help="Runtime mode: demo | live"),
    threshold: float = typer.Option(0.75, "--threshold", "-t", help="PoI consensus threshold"),
    approve: bool = typer.Option(
        True,
        "--approve/--deny",
        help="Simulate operator approval or denial on dangerous promote_release_gate",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON output"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show OpenMinion debug logs"),
    data_dir: Optional[Path] = typer.Option(None, "--data-dir", help="OpenMinion state directory"),
) -> None:
    """Run one Cortensor Proof-of-Inference verification workflow via OpenMinion 0.1 SDK."""
    _silence_noisy_logs(verbose)
    cfg = PoiGuardConfig.from_env(data_dir=data_dir)
    cfg.mode = mode
    cfg.consensus_threshold = threshold

    with PoiGuardService(cfg) as svc:
        record = svc.run_verification(
            prompt=prompt,
            release_id=release_id,
            scenario=scenario,
            quorum_threshold=threshold,
            approve_promotion=approve,
        )
        if json_output:
            console.print_json(record.model_dump_json())
        else:
            _render_run_record(record)


@app.command()
def demo(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show OpenMinion logs"),
    data_dir: Optional[Path] = typer.Option(None, "--data-dir", help="OpenMinion state directory"),
) -> None:
    """Run a full showcase across healthy quorum, Byzantine drift, URN retry, and failover."""
    _silence_noisy_logs(verbose)
    cfg = PoiGuardConfig.from_env(data_dir=data_dir)
    cfg.mode = "demo"

    console.print(
        Panel(
            f"[bold cyan]Cortensor Proof-of-Inference Guard v{__version__}[/bold cyan]\n"
            "Running 4 live OpenMinion 0.1.26 SDK scenarios against the embedded "
            "Cortensor Router v2 & Portal HTTP simulator (zero credentials required).",
            border_style="bright_blue",
        )
    )
    with PoiGuardService(cfg) as svc:
        for sc in ("healthy_quorum", "byzantine_drift", "urn_retry_recovery", "session_failover"):
            record = svc.run_verification(scenario=sc, approve_promotion=True)
            _render_run_record(record)

        bundle = svc.export_memory_bundle()
        console.print(
            Panel(
                f"Persisted [bold]{len(bundle['items'])}[/bold] release audits in OpenMinion "
                f"`{bundle['version']}` MemoryBundle. Total local router HTTP calls: "
                f"[bold]{svc.get_diagnostics()['simulator_requests_count']}[/bold].",
                title="Demo Summary",
                border_style="green",
            )
        )


@app.command()
def diagnostics(
    mode: str = typer.Option("demo", "--mode", "-m"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
    data_dir: Optional[Path] = typer.Option(None, "--data-dir"),
) -> None:
    """Inspect live OpenMinion APIRuntime posture, capability report, and self-model health."""
    _silence_noisy_logs(verbose)
    cfg = PoiGuardConfig.from_env(data_dir=data_dir)
    cfg.mode = mode
    with PoiGuardService(cfg) as svc:
        console.print_json(json.dumps(svc.get_diagnostics()))


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: int = typer.Option(8765, "--port", help="Bind port"),
    mode: str = typer.Option("demo", "--mode", "-m", help="Runtime mode: demo | live"),
    seed: bool = typer.Option(True, "--seed/--no-seed", help="Run one initial demo verification on boot"),
    data_dir: Optional[Path] = typer.Option(None, "--data-dir"),
) -> None:
    """Launch the interactive Cortensor PoI Guard Web Dashboard."""
    cfg = PoiGuardConfig.from_env(data_dir=data_dir)
    cfg.mode = mode
    console.print(
        Panel(
            f"[bold green]Starting Cortensor PoI Guard Web Dashboard[/bold green]\n"
            f"URL: [cyan]http://{host}:{port}[/cyan]\n"
            f"Mode: [magenta]{mode}[/magenta]  |  OpenMinion Runtime: [bold]active[/bold]",
            border_style="green",
        )
    )
    fastapi_app = create_app(config=cfg, seed_demo_run=seed)
    uvicorn.run(fastapi_app, host=host, port=port, log_level="warning")
