"""Rich CLI entrypoint for CorDoctor (Cortensor & OpenMinion 0.1.25 Runtime Doctor)."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from cordoctor.engine import (
    CorDoctorEngine,
    ProviderError,
    TurnTimeoutError,
    WorkflowOutcome,
)
from cordoctor.memory_store import IncidentRunbookStore
from cordoctor.router_sim import CortensorRouterSimulator, SIMULATOR_PROFILES
from cordoctor.scenarios import SCENARIOS, materialize_scenario
from cordoctor.tools import probe_cortensor_poi_sla_sync
from cordoctor.workbench import build_workbench_html, export_workbench_from_evidence_dir

console = Console()


def _load_local_dotenv(dotenv_path: Path | None = None) -> None:
    target = dotenv_path or (Path.cwd() / ".env")
    if not target.is_file():
        return
    for raw_line in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        val = val.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = val


def _interactive_prompt(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
    console.print(
        Panel(
            f"[bold yellow]OpenMinion Action Policy Confirmation Required[/bold yellow]\n"
            f"Tool: [cyan]{tool_name}[/cyan]\n"
            f"Approval ID: [dim]{approval_id}[/dim]\n"
            f"Arguments: [white]{json.dumps(args, indent=2)}[/white]",
            title="Human-in-the-Loop Gate",
            border_style="yellow",
        )
    )
    answer = console.input("[bold]Allow this write remediation once? [y/N]: [/bold]").strip().lower()
    return answer in {"y", "yes", "allow", "allow_once"}


def _render_poi_panel(poi: dict[str, Any]) -> None:
    verdict = str(poi.get("poi_verdict", "UNKNOWN"))
    color = "green" if verdict == "PASS" else ("yellow" if verdict == "DEGRADED" else "red")
    console.print(
        Panel(
            f"Endpoint: [cyan]{poi.get('target_url')}[/cyan] ({poi.get('api_mode')})\n"
            f"Verdict: [{color}][bold]{verdict}[/bold][/{color}]  |  "
            f"PoI Agreement: [bold]{poi.get('poi_agreement')}[/bold] (min {poi.get('poi_min_agreement')})  |  "
            f"Success: {poi.get('rounds_succeeded')}/{poi.get('rounds_requested')}\n"
            f"Latency: p50=[bold]{poi.get('p50_ms')}ms[/bold], p95=[bold]{poi.get('p95_ms')}ms[/bold] "
            f"(SLA {poi.get('latency_sla_ms')}ms)  |  EMPTY_URN: {poi.get('empty_urn_count')}\n"
            f"Evidence SHA-256: [dim]{poi.get('evidence_sha256', '')[:24]}...[/dim]",
            title="Cortensor Router v2 / Portal PoI & SLA Probe",
            border_style=color,
        )
    )


def _render_outcome(outcome: WorkflowOutcome) -> None:
    report = outcome.report
    status_color = {
        "healthy": "green",
        "degraded": "yellow",
        "critical": "red",
    }.get(report.overall_status, "white")

    console.print(
        Panel(
            f"[bold]{report.incident_title}[/bold]\n"
            f"Overall Status: [{status_color}][bold]{report.overall_status.upper()}[/bold][/{status_color}]  |  "
            f"OpenMinion: [cyan]v{outcome.openminion_version}[/cyan]  |  "
            f"Session: [cyan]{outcome.session_id}[/cyan]\n"
            f"Stream Events: [magenta]{outcome.progress_events_count}[/magenta]  |  "
            f"Timeline Entries: [magenta]{outcome.session_timeline.get('event_count', len(outcome.session_timeline.get('entries', [])))}[/magenta]  |  "
            f"Plugin Tools: [green]{len(outcome.plugin_tools_loaded)}[/green]\n"
            f"Cortensor/Provider Readiness: {report.cortensor_readiness}\n"
            f"Matched MemoryBundle Runbook: [bold]{report.matched_runbook_id or 'None (new signature)'}[/bold]\n"
            f"Receipt SHA-256: [dim]{outcome.receipt_sha256[:24]}...[/dim]\n\n"
            f"[dim]{report.root_cause_summary}[/dim]",
            title="CorDoctor Diagnostic Verdict (Pydantic DoctorReport)",
            border_style=status_color,
        )
    )

    if outcome.poi_probe is not None:
        _render_poi_panel(outcome.poi_probe)

    if report.findings:
        ftable = Table(title="Detected Workspace, Runtime & PoI Findings", show_lines=True)
        ftable.add_column("Severity", style="bold")
        ftable.add_column("Code", style="cyan")
        ftable.add_column("Component")
        ftable.add_column("Evidence")
        ftable.add_column("Remediation Code", style="green")
        for f in report.findings:
            sev_style = "red" if f.severity == "critical" else ("yellow" if f.severity == "high" else "blue")
            ftable.add_row(
                f"[{sev_style}]{f.severity.upper()}[/{sev_style}]",
                f.code,
                f.component,
                f.evidence,
                f.remediation_code,
            )
        console.print(ftable)

    sec = outcome.security_audit
    sec_color = "green" if sec.secret_hygiene_ok else "red"
    risk_lines = "\n".join(f"• {item}" for item in sec.risk_items) or "• None"
    console.print(
        Panel(
            f"Secret Hygiene OK: [{sec_color}][bold]{sec.secret_hygiene_ok}[/bold][/{sec_color}]\n"
            f"Policy Posture: {sec.policy_posture}\n"
            f"Risks:\n{risk_lines}",
            title="Subagent Delegation — cortensor_security_auditor",
            border_style=sec_color,
        )
    )

    if outcome.approval_events:
        ev_lines = [
            f"• tool=[cyan]{e['tool_name']}[/cyan] approval_id=[dim]{e['approval_id']}[/dim] -> "
            f"decision=[bold]{e['decision']}[/bold]"
            for e in outcome.approval_events
        ]
        border = "green" if outcome.remediation_executed else "yellow"
        console.print(
            Panel(
                "\n".join(ev_lines) + f"\n\nAgent Reply: {outcome.remediation_reply}",
                title=f"OpenMinion Action Policy Gate (mode={outcome.approval_mode})",
                border_style=border,
            )
        )

    if outcome.verification is not None:
        ver = outcome.verification
        vcolor = "green" if ver.resolved else "yellow"
        console.print(
            Panel(
                f"Resolved: [{vcolor}][bold]{ver.resolved}[/bold][/{vcolor}]  |  "
                f"Post-Fix Status: [{vcolor}]{ver.overall_status.upper()}[/{vcolor}]\n"
                f"Summary: {ver.verification_summary}\n"
                f"Saved MemoryBundle Runbook ID: [bold cyan]{outcome.saved_runbook_id}[/bold cyan]",
                title="Same-Session Post-Remediation Verification & MemoryBundle",
                border_style=vcolor,
            )
        )

    mtable = Table(title="OpenMinion 0.1.25 SDK Turn Telemetry")
    mtable.add_column("Stage", style="cyan")
    mtable.add_column("Run ID", style="dim")
    mtable.add_column("LLM Calls", justify="right")
    mtable.add_column("Tool Calls", justify="right")
    mtable.add_column("Input Tok", justify="right")
    mtable.add_column("Output Tok", justify="right")
    mtable.add_column("Duration (ms)", justify="right")
    for m in outcome.metrics:
        mtable.add_row(
            m.stage,
            (m.run_id or "-")[:12],
            str(m.llm_calls),
            str(m.tool_calls),
            str(m.input_tokens),
            str(m.output_tokens),
            str(m.duration_ms),
        )
    console.print(mtable)


def _outcome_to_dict(outcome: WorkflowOutcome) -> dict[str, Any]:
    return {
        "workspace_dir": outcome.workspace_dir,
        "session_id": outcome.session_id,
        "openminion_version": outcome.openminion_version,
        "approval_mode": outcome.approval_mode,
        "remediation_executed": outcome.remediation_executed,
        "saved_runbook_id": outcome.saved_runbook_id,
        "progress_events_count": outcome.progress_events_count,
        "plugin_tools_loaded": outcome.plugin_tools_loaded,
        "durable_audit_count": outcome.durable_audit_count,
        "durable_approvals": outcome.durable_approvals,
        "session_timeline": outcome.session_timeline,
        "poi_probe": outcome.poi_probe,
        "config_before": outcome.config_before,
        "config_after": outcome.config_after,
        "receipt_sha256": outcome.receipt_sha256,
        "report": outcome.report.model_dump(mode="json"),
        "security_audit": outcome.security_audit.model_dump(mode="json"),
        "approval_events": outcome.approval_events,
        "verification": (
            outcome.verification.model_dump(mode="json")
            if outcome.verification is not None
            else None
        ),
        "metrics": [asdict(m) for m in outcome.metrics],
    }


def main(argv: list[str] | None = None) -> int:
    _load_local_dotenv()
    parser = argparse.ArgumentParser(
        prog="cordoctor",
        description="CorDoctor v0.2.0 — Cortensor & OpenMinion 0.1.25 Runtime Diagnostics + PoI Remediation Agent",
    )
    parser.add_argument(
        "--runtime-dir",
        default=None,
        help="Directory for CorDoctor's OpenMinion runtime state (defaults to .openminion-cordoctor)",
    )
    parser.add_argument(
        "--memory-bundle",
        default=None,
        help="Path to portable MemoryBundle JSON (defaults to <runtime-dir>/incident_memory_bundle.json)",
    )
    parser.add_argument(
        "--provider-preset",
        choices=("auto", "openai-compatible", "cortensor-portal", "cortensor-router"),
        default="auto",
    )
    parser.add_argument("--timeout", type=float, default=120.0)

    sub = parser.add_subparsers(dest="command", required=True)

    p_diag = sub.add_parser("diagnose", help="Run read-only OpenMinion diagnosis on a workspace")
    p_diag.add_argument("workspace", help="Path to target Cortensor/OpenMinion workspace")
    p_diag.add_argument("--router-url", default=None, help="Optional Cortensor Router/Portal URL for live PoI/SLA probing")
    p_diag.add_argument("--json-out", default=None, help="Optional path to write JSON report")
    p_diag.add_argument("--html-out", default=None, help="Optional path to write standalone HTML report")

    p_heal = sub.add_parser("heal", help="Diagnose and run approval-gated remediation + verification")
    p_heal.add_argument("workspace", help="Path to target Cortensor/OpenMinion workspace")
    p_heal.add_argument("--router-url", default=None, help="Optional Cortensor Router/Portal URL for live PoI/SLA probing")
    p_heal.add_argument(
        "--approval",
        choices=("ask", "allow_once", "deny"),
        default="ask",
        help="Operator policy decision for write-gated remediation @tool",
    )
    p_heal.add_argument("--json-out", default=None, help="Optional path to write JSON report")
    p_heal.add_argument("--html-out", default=None, help="Optional path to write standalone HTML report")

    p_demo = sub.add_parser(
        "demo",
        help="Materialize a realistic broken Cortensor/OpenMinion scenario and run live diagnosis + remediation",
    )
    p_demo.add_argument(
        "--scenario",
        choices=(*SCENARIOS.keys(),),
        default="cortensor-router-broken",
        help="Broken workspace fixture to materialize and heal",
    )
    p_demo.add_argument(
        "--approval",
        choices=("allow_once", "deny", "ask"),
        default="allow_once",
    )
    p_demo.add_argument(
        "--router-sim",
        choices=("none", *SIMULATOR_PROFILES.keys()),
        default="none",
        help="Optional local deterministic Cortensor Router v2 simulator profile for live PoI/SLA probing",
    )
    p_demo.add_argument(
        "--target-dir",
        default=None,
        help="Optional directory to materialize the demo workspace into",
    )
    p_demo.add_argument("--json-out", default=None, help="Optional path to write JSON report")
    p_demo.add_argument("--html-out", default=None, help="Optional path to write standalone HTML report")

    p_probe = sub.add_parser(
        "probe-router",
        help="Zero-API-key standalone Cortensor Router v2 / Portal PoI consensus & SLA latency probe",
    )
    p_probe.add_argument("--url", default=None, help="Live Cortensor Router v2 or Portal URL")
    p_probe.add_argument(
        "--sim-profile",
        choices=(*SIMULATOR_PROFILES.keys(),),
        default=None,
        help="Run against a local deterministic Cortensor Router v2 simulator profile",
    )
    p_probe.add_argument("--rounds", type=int, default=3)
    p_probe.add_argument("--latency-sla-ms", type=float, default=1500.0)
    p_probe.add_argument("--poi-min-agreement", type=float, default=0.75)
    p_probe.add_argument("--json-out", default=None)

    p_xray = sub.add_parser(
        "runtime-xray",
        help="Inspect OpenMinion 0.1.25 APIRuntime posture, manifest plugin tools, capabilities, and stream handle",
    )
    p_xray.add_argument(
        "--stream-probe",
        action="store_true",
        help="Submit a live turn via APIRuntime.submit_turn() and stream TurnChunks",
    )
    p_xray.add_argument("--json-out", default=None)

    p_wb = sub.add_parser(
        "export-workbench",
        help="Build the zero-install interactive HTML diagnostic workbench from evidence/*.json",
    )
    p_wb.add_argument("--evidence-dir", default="evidence")
    p_wb.add_argument("--output", default="docs/index.html")

    sub.add_parser("memory", help="Inspect stored MemoryBundle incident runbooks")

    args = parser.parse_args(argv)
    runtime_root = Path(args.runtime_dir or (Path.cwd() / ".openminion-cordoctor")).resolve()
    bundle_path = Path(
        args.memory_bundle or (runtime_root / "incident_memory_bundle.json")
    ).resolve()

    if args.command == "memory":
        store = IncidentRunbookStore(bundle_path)
        bundle = store.load()
        console.print_json(bundle.to_json())
        return 0

    if args.command == "export-workbench":
        out_path = export_workbench_from_evidence_dir(
            Path(args.evidence_dir).expanduser().resolve(),
            Path(args.output).expanduser().resolve(),
        )
        console.print(f"[green]Exported zero-install interactive HTML workbench to {out_path}[/green]")
        return 0

    if args.command == "probe-router":
        if not args.url and not args.sim_profile:
            console.print("[red]Provide either --url <endpoint> or --sim-profile <profile>[/red]")
            return 2
        if args.sim_profile:
            with CortensorRouterSimulator(profile=args.sim_profile) as sim:
                result = probe_cortensor_poi_sla_sync(
                    sim.completions_url,
                    rounds=args.rounds,
                    latency_sla_ms=args.latency_sla_ms,
                    poi_min_agreement=args.poi_min_agreement,
                )
        else:
            result = probe_cortensor_poi_sla_sync(
                args.url,
                rounds=args.rounds,
                latency_sla_ms=args.latency_sla_ms,
                poi_min_agreement=args.poi_min_agreement,
            )
        _render_poi_panel(result)
        if args.json_out:
            out_file = Path(args.json_out).expanduser().resolve()
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            console.print(f"[green]Saved PoI/SLA probe evidence to {out_file}[/green]")
        return 0 if result.get("ok") else 1

    try:
        with CorDoctorEngine(
            runtime_root=runtime_root,
            memory_bundle_path=bundle_path,
            provider_preset=args.provider_preset,
            turn_timeout_seconds=args.timeout,
        ) as engine:
            if args.command == "runtime-xray":
                xray = engine.runtime_xray(run_stream_probe=args.stream_probe)
                console.print_json(json.dumps(xray, indent=2))
                if args.json_out:
                    out_file = Path(args.json_out).expanduser().resolve()
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_text(json.dumps(xray, indent=2) + "\n", encoding="utf-8")
                return 0

            if args.command == "diagnose":
                outcome = engine.run_workflow(
                    args.workspace,
                    heal=False,
                    router_probe_url=args.router_url,
                    on_stage=lambda s: console.print(f"[bold blue]▸ {s}[/bold blue]"),
                )
            elif args.command == "heal":
                outcome = engine.run_workflow(
                    args.workspace,
                    heal=True,
                    approval_mode=args.approval,
                    interactive_approver=_interactive_prompt,
                    router_probe_url=args.router_url,
                    on_stage=lambda s: console.print(f"[bold blue]▸ {s}[/bold blue]"),
                )
            elif args.command == "demo":
                demo_dir = (
                    Path(args.target_dir).resolve()
                    if args.target_dir
                    else Path(tempfile.mkdtemp(prefix=f"cordoctor-{args.scenario}-"))
                )
                materialize_scenario(args.scenario, demo_dir)
                sim_profile = args.router_sim
                if sim_profile == "none" and args.scenario == "poi-consensus-drift":
                    sim_profile = "poi_drift"
                info = SCENARIOS[args.scenario]
                console.print(
                    Panel(
                        f"[bold]{info['title']}[/bold]\n{info['description']}\n"
                        f"Workspace: [cyan]{demo_dir}[/cyan]\n"
                        f"Router Simulator Profile: [magenta]{sim_profile}[/magenta]",
                        title=f"Scenario Fixture: {args.scenario}",
                        border_style="magenta",
                    )
                )
                sim_ctx = (
                    CortensorRouterSimulator(profile=sim_profile)
                    if sim_profile != "none"
                    else nullcontext(None)
                )
                with sim_ctx as sim:
                    probe_url = sim.completions_url if sim is not None else None
                    outcome = engine.run_workflow(
                        demo_dir,
                        heal=True,
                        approval_mode=args.approval,
                        interactive_approver=_interactive_prompt,
                        router_probe_url=probe_url,
                        on_stage=lambda s: console.print(f"[bold blue]▸ {s}[/bold blue]"),
                    )
            else:
                return 2

            _render_outcome(outcome)
            outcome_dict = _outcome_to_dict(outcome)
            if getattr(args, "json_out", None):
                out_file = Path(args.json_out).expanduser().resolve()
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_text(
                    json.dumps(outcome_dict, indent=2) + "\n",
                    encoding="utf-8",
                )
                console.print(f"[green]Saved structured run evidence to {out_file}[/green]")
            if getattr(args, "html_out", None):
                html_file = Path(args.html_out).expanduser().resolve()
                html_file.parent.mkdir(parents=True, exist_ok=True)
                html_file.write_text(
                    build_workbench_html([outcome_dict]),
                    encoding="utf-8",
                )
                console.print(f"[green]Saved interactive HTML report to {html_file}[/green]")
            return 0

    except ProviderError as exc:
        console.print(
            f"[bold red]OpenMinion ProviderError ({exc.code}):[/bold red] {exc.message}"
        )
        return 1
    except TurnTimeoutError as exc:
        console.print(f"[bold red]OpenMinion TurnTimeoutError:[/bold red] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
