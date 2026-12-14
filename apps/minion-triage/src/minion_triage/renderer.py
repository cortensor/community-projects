"""Markdown report generation and Rich terminal presentation for MinionTriage."""

from __future__ import annotations

import json
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from .models import TriageReport

DEMO_MODE_BANNER = "DEMO MODE: local-replay canned responses (no real model inference)"


def render_markdown_report(report: TriageReport) -> str:
    """Render a judge-ready, human-readable Markdown triage report."""
    issue = report.issue
    cls = report.classification
    repro = report.repro_plan
    tel = report.telemetry

    lines: list[str] = []
    if tel.provider == "local-replay":
        lines.extend(
            [
                "> [!WARNING]",
                f"> **{DEMO_MODE_BANNER}** — OpenMinion 0.1 runtime primitives executed against deterministic local HTTP replay fixtures.",
                "",
            ]
        )

    lines.extend(
        [
            f"# MinionTriage Report — `{issue.repo}#{issue.number}`",
            "",
            f"> **{issue.title}**",
            "",
            "| Field | Value |",
            "| --- | --- |",
            f"| Source | `{issue.source}` ({issue.url or 'local'}) |",
            f"| Severity | **{cls.severity}** (confidence: `{cls.confidence:.2f}`) |",
            f"| Root-Cause Area | `{cls.root_cause_area}` |",
            f"| Recommended Labels | {', '.join(f'`{lbl}`' for lbl in cls.recommended_labels) or 'none'} |",
            f"| OpenMinion Runtime | `openminion {tel.openminion_version}` |",
            f"| Provider / Model | `{tel.provider}` (`{tel.model}`) |",
            f"| Total Runtime | `{tel.total_duration_ms} ms` |",
            "",
            "## Executive Summary",
            "",
            report.executive_summary,
            "",
            "## Root-Cause Classification",
            "",
            f"- **Priority Rationale:** {cls.priority_rationale}",
            f"- **Suspected Root Cause:** {cls.suspected_root_cause}",
            "",
            "## Target Repository File Verification",
            "",
            "| Referenced Path | Status | Lines | Matched Symbols | Notes |",
            "| --- | --- | ---: | --- | --- |",
        ]
    )
    for item in cls.verified_files:
        symbols = ", ".join(f"`{s}`" for s in item.matched_symbols) or "—"
        lines.append(
            f"| `{item.path}` | `{item.status}` | {item.line_count} | {symbols} | {item.notes} |"
        )

    lines.extend(
        [
            "",
            "## Minimal Reproduction Checklist",
            "",
            "### Prerequisites",
            "",
        ]
    )
    for prereq in repro.environment_prerequisites:
        lines.append(f"- {prereq}")

    lines.extend(["", "### Steps", ""])
    for idx, step in enumerate(repro.reproduction_steps, start=1):
        lines.append(f"{idx}. {step}")

    lines.extend(
        [
            "",
            f"- **Actual Behavior:** {repro.actual_behavior}",
            f"- **Expected Behavior:** {repro.expected_behavior}",
            "",
            f"## Minimal Test Stub (`{repro.test_framework}` → `{repro.suggested_test_path}`)",
            "",
            f"**Policy Gate Outcome:** {report.stub_write_status}",
            "",
            f"```{'typescript' if repro.test_framework == 'vitest' else 'python'}",
            repro.test_stub_code.rstrip(),
            "```",
            "",
            "## OpenMinion 0.1 Execution Telemetry",
            "",
            "| Stage | OpenMinion Primitive | Session ID | Run State | Duration (ms) | Stream Events |",
            "| --- | --- | --- | --- | ---: | ---: |",
        ]
    )
    for stage in tel.stages:
        lines.append(
            f"| `{stage.stage}` | {stage.openminion_primitive} | "
            f"`{stage.session_id or '—'}` | `{stage.run_state or 'completed'}` | "
            f"{stage.duration_ms} | {stage.stream_events} |"
        )

    lines.extend(
        [
            "",
            "### ActionPolicy Approval Audit Trail",
            "",
        ]
    )
    if tel.approvals:
        for approval in tel.approvals:
            lines.append(
                f"- Tool `{approval.tool_name}` (approval `{approval.approval_id}`): "
                f"**{approval.decision}** (args keys: `{', '.join(approval.args_keys)}`)"
            )
    else:
        lines.append("- No approval prompts triggered.")

    lines.extend(
        [
            "",
            "### Building Blocks Exercised",
            "",
        ]
    )
    for block in tel.building_blocks_exercised:
        lines.append(f"- {block}")

    return "\n".join(lines) + "\n"


def save_report_artifacts(
    report: TriageReport,
    *,
    markdown_path: Path,
    telemetry_path: Path,
) -> tuple[Path, Path]:
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    telemetry_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
    telemetry_path.write_text(
        json.dumps(report.telemetry.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return markdown_path, telemetry_path


def print_rich_report(report: TriageReport, console: Console | None = None) -> None:
    """Display a crisp, demo-ready terminal summary for OBS recording."""
    out = console or Console()
    cls = report.classification
    repro = report.repro_plan
    tel = report.telemetry

    if tel.provider == "local-replay":
        out.print(
            Panel(
                f"[bold yellow]{DEMO_MODE_BANNER}[/bold yellow]",
                border_style="yellow",
            )
        )

    out.print(
        Panel.fit(
            f"[bold cyan]MinionTriage[/bold cyan]  |  "
            f"[bold]{report.issue.repo}#{report.issue.number}[/bold]\n"
            f"{report.issue.title}\n"
            f"[dim]OpenMinion {tel.openminion_version} · provider={tel.provider} · "
            f"model={tel.model} · {tel.total_duration_ms} ms[/dim]",
            border_style="cyan",
        )
    )

    out.print(
        Panel(
            f"[bold]Severity:[/bold] {cls.severity}  "
            f"([bold]Confidence:[/bold] {cls.confidence:.2f})\n"
            f"[bold]Area:[/bold] {cls.root_cause_area}\n"
            f"[bold]Root Cause:[/bold] {cls.suspected_root_cause}\n"
            f"[bold]Executive Brief:[/bold] {report.executive_summary}",
            title="Classification & Summary",
            border_style="green",
        )
    )

    files_table = Table(title="Verified Target Repository Files", show_lines=False)
    files_table.add_column("Path", style="cyan")
    files_table.add_column("Status", style="bold")
    files_table.add_column("Lines", justify="right")
    files_table.add_column("Symbols")
    for f in cls.verified_files:
        color = "green" if f.exists else "yellow"
        files_table.add_row(
            f.path,
            f"[{color}]{f.status}[/{color}]",
            str(f.line_count),
            ", ".join(f.matched_symbols) or "—",
        )
    out.print(files_table)

    lang = "typescript" if repro.test_framework == "vitest" else "python"
    out.print(
        Panel(
            Syntax(repro.test_stub_code.rstrip(), lang, theme="monokai", line_numbers=True),
            title=f"Generated {repro.test_framework} Stub -> {repro.suggested_test_path}",
            subtitle=report.stub_write_status,
            border_style="magenta",
        )
    )

    tel_table = Table(title="OpenMinion 0.1 Stage Telemetry")
    tel_table.add_column("Stage", style="cyan")
    tel_table.add_column("Primitive")
    tel_table.add_column("State", style="green")
    tel_table.add_column("ms", justify="right")
    tel_table.add_column("Events", justify="right")
    for stage in tel.stages:
        tel_table.add_row(
            stage.stage,
            stage.openminion_primitive,
            stage.run_state or "completed",
            str(stage.duration_ms),
            str(stage.stream_events),
        )
    out.print(tel_table)
