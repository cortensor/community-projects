"""Rich terminal rendering and Markdown / JSON report formatting for MinionProbe."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from minionprobe import __version__
from minionprobe.models import (
    AgentDiagnosisOutput,
    PatchExecutionResult,
    ProjectDiagnosticReport,
    RegressionCaseResult,
    RegressionReport,
)


def render_demo_header(
    console: Console,
    *,
    model: str,
    openminion_version: str,
    python_version: str,
) -> None:
    """Render a compact 80-100 column header panel for `minionprobe demo`."""
    meta = Text()
    meta.append("OpenMinion ", style="dim")
    meta.append(openminion_version, style="bold cyan")
    meta.append(" · Python ", style="dim")
    meta.append(python_version, style="bold")
    meta.append(" · Model: ", style="dim")
    meta.append(model, style="bold magenta")

    pipeline = Text()
    pipeline.append("Pipeline: ", style="dim")
    pipeline.append("1 Diagnose", style="bold cyan")
    pipeline.append(" ──▶ ", style="dim")
    pipeline.append("2 Reject", style="bold yellow")
    pipeline.append(" ──▶ ", style="dim")
    pipeline.append("3 Approve", style="bold green")
    pipeline.append(" ──▶ ", style="dim")
    pipeline.append("4 Regress", style="bold blue")

    title = Text(f"MinionProbe {__version__}", style="bold cyan")
    console.print(
        Panel(
            Group(meta, pipeline),
            title=title,
            border_style="cyan",
            box=box.ROUNDED,
            padding=(0, 1),
            expand=False,
        )
    )


def render_step_header(
    console: Console,
    step_num: int,
    title: str,
    tag: str = "",
    *,
    style: str = "cyan",
) -> None:
    """Render a crisp single-line step divider."""
    heading = Text()
    heading.append(f"Step {step_num} · ", style=f"bold {style}")
    heading.append(title, style="bold")
    if tag:
        heading.append(f" ({tag})", style="dim")
    console.print()
    console.print(Rule(heading, style=style, align="left"))


def render_diagnostic_report(
    console: Console,
    report: ProjectDiagnosticReport,
    agent_output: AgentDiagnosisOutput | None = None,
    turn_meta: dict[str, Any] | None = None,
) -> None:
    """Render a compact, readable diagnostic report using safe Rich Text objects."""
    status_styles = {"broken": "bold red", "healthy": "bold green", "degraded": "bold yellow"}
    count = len(report.findings)

    header = Text()
    header.append(f" {report.overall_status.upper()} ", style=f"{status_styles[report.overall_status]} reverse")
    header.append(
        f"  {count} {'finding' if count == 1 else 'findings'}"
        f" · provider={report.active_provider or '-'}"
        f" · action_policy={report.action_policy_mode or '-'}",
        style="bold",
    )
    console.print(header)

    if report.findings:
        table = Table(
            box=box.ROUNDED,
            show_header=True,
            header_style="bold dim",
            padding=(0, 1),
            expand=False,
        )
        table.add_column("Severity", width=8, no_wrap=True)
        table.add_column("Field", max_width=28, overflow="fold")
        table.add_column("Issue & Risk", max_width=56, overflow="fold")

        sev_map = {
            "error": ("ERROR", "bold red"),
            "warning": ("WARN", "bold yellow"),
            "info": ("INFO", "cyan"),
        }
        for finding in report.findings:
            label, style = sev_map.get(finding.severity, (finding.severity.upper(), "bold"))
            detail = Text()
            detail.append(finding.code, style="bold")
            if finding.message:
                detail.append(f"\n{finding.message}", style="dim")
            table.add_row(
                Text(label, style=style),
                Text(finding.field_path or "-", style="cyan"),
                detail,
            )
        console.print(table)
    else:
        console.print(Text("  No configuration or integrity issues found.", style="green"))

    dbs = report.databases
    t = report.traces
    if dbs:
        checked = sum(not db.skipped for db in dbs)
        skipped = sum(db.skipped for db in dbs)
        failed = sum(not db.skipped and not db.integrity_ok for db in dbs)
        sqlite_line = Text("SQLite: ", style="dim")
        sqlite_line.append(
            f"{checked} checked · {skipped} skipped · {failed} failed",
            style="red" if failed else "green",
        )
        console.print(sqlite_line)
    else:
        console.print(Text("SQLite: none found", style="dim"))

    if t.files_found:
        trace_line = Text("Traces: ", style="dim")
        trace_line.append(
            f"{t.files_checked} checked · {t.files_skipped} skipped · "
            f"{t.read_errors} unreadable · {t.error_events} errors · "
            f"{t.malformed_lines} malformed"
        )
        console.print(trace_line)

    if agent_output and turn_meta:
        if turn_meta.get("synthesis_retry"):
            console.print(Text("Read-only synthesis retried with checked evidence.", style="yellow"))
        if turn_meta.get("validation_fallback"):
            fallback_line = Text("Static Fallback · ", style="bold yellow")
            fallback_line.append(agent_output.summary, style="yellow")
            console.print(fallback_line)
        else:
            verdict_line = Text("Agent Verdict: ", style="bold")
            verdict_line.append(
                agent_output.status.upper(),
                style=status_styles.get(agent_output.status, "bold"),
            )
            verdict_line.append(f" · {agent_output.summary[:160]}")
            console.print(verdict_line)
        tools_line = Text("Tools: ", style="dim")
        tools_line.append(", ".join(turn_meta["tools_invoked"]) or "none", style="cyan")
        console.print(tools_line)


def _format_case_highlights(case: RegressionCaseResult) -> Text:
    """Build a compact, scannable highlights cell for one regression case."""
    failures: list[str] = []
    tools: list[str] = []
    approvals: list[bool] = []
    expected_errors: list[str] = []
    for step in case.steps:
        failures.extend(f"step {step.step_index + 1}: {f}" for f in step.failures)
        for tool_name in step.tools_invoked:
            if tool_name not in tools:
                tools.append(tool_name)
        for appr in step.approvals_requested:
            approvals.append(bool(appr.get("approved")))
        if step.error_type and not step.failures:
            expected_errors.append(step.error_type)

    if failures:
        return Text("; ".join(failures)[:140], style="red")

    parts: list[str] = []
    if len(case.steps) > 1 and case.category == "session_resume":
        parts.append(f"resumed ({len(case.steps)} turns)")
    if tools:
        parts.append("tools: " + ", ".join(tools))
    if approvals:
        if all(not a for a in approvals):
            parts.append("approval=denied (0 writes)")
        elif all(approvals):
            parts.append("approval=granted")
        else:
            parts.append("approvals=" + ",".join("yes" if a else "no" for a in approvals))
    if expected_errors:
        parts.append("caught " + ", ".join(expected_errors))
    if not parts:
        parts.append(case.category.replace("_", " ") + " verified")
    return Text(" · ".join(parts), style="dim")


def render_regression_report(console: Console, report: RegressionReport) -> None:
    """Render an aligned Rich regression table with PASS/FAIL badges."""
    summary = Text()
    summary.append("Model: ", style="dim")
    summary.append(report.model, style="bold")
    summary.append(" · Passed: ", style="dim")
    summary.append(
        f"{report.passed_cases}/{report.total_cases}",
        style="bold red" if report.failed_cases else "bold green",
    )
    summary.append(f" ({report.total_duration_ms / 1000:.1f}s)", style="dim")
    console.print(summary)

    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold dim",
        padding=(0, 1),
        expand=False,
    )
    table.add_column("Status", width=6, no_wrap=True)
    table.add_column("Case", max_width=28, overflow="fold")
    table.add_column("Time", justify="right", width=6, no_wrap=True)
    table.add_column("Highlights", max_width=46, overflow="fold")

    for case in report.cases:
        badge = Text("PASS", style="bold green") if case.passed else Text("FAIL", style="bold red")
        elapsed = (
            f"{case.duration_ms / 1000:.1f}s"
            if case.duration_ms >= 1000
            else f"{case.duration_ms:.0f}ms"
        )
        table.add_row(
            badge,
            Text(case.id, style="bold" if not case.passed else ""),
            Text(elapsed, style="dim"),
            _format_case_highlights(case),
        )
    console.print(table)
    if report.trace_path:
        trace_line = Text("Trace: ", style="dim")
        trace_line.append(report.trace_path, style="cyan")
        console.print(trace_line)


def render_patch_result(console: Console, result: PatchExecutionResult) -> None:
    """Render an ActionPolicy shield panel for rejected, approved, or unverified patches."""
    lines: list[Text] = []

    if result.verified and not result.approved:
        header = Text()
        header.append("Tool: ", style="dim")
        header.append(result.tool_name, style="bold")
        header.append(" (WRITE_SAFE) · Decision: ", style="dim")
        header.append("REJECTED", style="bold yellow")
        lines.append(header)

        unchanged = Text()
        unchanged.append("Impact: ", style="dim")
        unchanged.append("0 bytes modified", style="bold green")
        unchanged.append(" · ", style="dim")
        unchanged.append(result.note, style="yellow")
        lines.append(unchanged)

        sha = Text()
        sha.append("SHA-256: ", style="dim")
        sha.append(f"{result.before_hash[:12]} → {result.after_hash[:12]}", style="bold")
        sha.append(" (identical)", style="green")
        lines.append(sha)

        console.print(
            Panel(
                Group(*lines),
                title=Text("[BLOCKED · ActionPolicy]", style="bold yellow"),
                border_style="yellow",
                box=box.ROUNDED,
                padding=(0, 1),
                expand=False,
            )
        )
        return

    if result.verified and result.applied:
        header = Text()
        header.append("Tool: ", style="dim")
        header.append(result.tool_name, style="bold")
        header.append(" (WRITE_SAFE) · Decision: ", style="dim")
        header.append("APPROVED", style="bold green")
        lines.append(header)

        if result.field_diffs:
            lines.append(Text("Config Diff:", style="bold dim"))
            for diff in result.field_diffs:
                row = Text("  ")
                row.append(diff["field"], style="cyan")
                row.append(": ", style="dim")
                row.append(diff["before"], style="red")
                row.append(" → ", style="dim")
                row.append(diff["after"], style="bold green")
                lines.append(row)
        elif result.changes:
            row = Text("Changed: ", style="dim")
            row.append(", ".join(result.changes), style="green")
            lines.append(row)

        if result.backup_path:
            bak = Text("Backup: ", style="dim")
            bak.append(Path(result.backup_path).name, style="bold")
            bak.append(" (0600 private · atomic replace)", style="dim")
            lines.append(bak)

        sha = Text("SHA-256: ", style="dim")
        sha.append(result.before_hash[:12], style="red")
        sha.append(" → ", style="dim")
        sha.append(result.after_hash[:12], style="green")
        lines.append(sha)

        if result.recheck:
            transition = Text("Status: ", style="dim")
            if result.before_status is not None and result.before_findings is not None:
                after_count = result.after_findings if result.after_findings is not None else 0
                transition.append(
                    f"{result.before_status.upper()} ({result.before_findings})",
                    style="bold red",
                )
                transition.append(" ━━▶ ", style="dim")
                transition.append(
                    f"{result.recheck.upper()} ({after_count})",
                    style="bold green",
                )
            else:
                transition.append(f"Re-check: {result.recheck.upper()}", style="bold green")
            lines.append(transition)

        console.print(
            Panel(
                Group(*lines),
                title=Text("[APPROVED · ActionPolicy]", style="bold green"),
                border_style="green",
                box=box.ROUNDED,
                padding=(0, 1),
                expand=False,
            )
        )
        return

    # Unverified or failed state
    lines.append(Text(result.note, style="bold red"))
    lines.append(Text(f"SHA-256: {result.before_hash[:12]} → {result.after_hash[:12]}"))
    if result.backup_path:
        lines.append(Text(f"Backup: {Path(result.backup_path).name}"))
    if result.changes:
        lines.append(Text("Changed: " + ", ".join(result.changes)))
    if result.recheck:
        lines.append(Text(f"Re-check: {result.recheck.upper()}", style="red"))
    console.print(
        Panel(
            Group(*lines),
            title=Text("[UNVERIFIED · ActionPolicy]", style="bold red"),
            border_style="red",
            box=box.ROUNDED,
            padding=(0, 1),
            expand=False,
        )
    )


def render_demo_summary(
    console: Console,
    *,
    before_status: str,
    before_findings: int,
    after_status: str,
    after_findings: int,
    regression: RegressionReport,
    trace_path: Path,
    reg_trace_path: Path,
) -> None:
    """Render a crisp 4-line summary panel at the end of `minionprobe demo`."""
    diag = Text("Diagnosis:     ", style="dim")
    diag.append(f"{before_status.upper()} ({before_findings})", style="bold red")
    diag.append(" ━━▶ ", style="dim")
    diag.append(f"{after_status.upper()} ({after_findings})", style="bold green")

    policy = Text("ActionPolicy:  ", style="dim")
    policy.append("Reject = 0B changed", style="bold yellow")
    policy.append(" · ", style="dim")
    policy.append("Approve = Backup + Atomic", style="bold green")

    reg = Text("Regression:    ", style="dim")
    reg.append(
        f"{regression.passed_cases}/{regression.total_cases} PASS",
        style="bold green" if not regression.failed_cases else "bold red",
    )
    reg.append(f" ({regression.total_duration_ms / 1000:.1f}s)", style="dim")

    traces = Text("Traces:        ", style="dim")
    traces.append(f"{trace_path} · {reg_trace_path}", style="cyan")

    console.print()
    console.print(
        Panel(
            Group(diag, policy, reg, traces),
            title=Text("MinionProbe Run Summary", style="bold green"),
            border_style="green",
            box=box.ROUNDED,
            padding=(0, 1),
            expand=False,
        )
    )


def regression_report_to_markdown(report: RegressionReport) -> str:
    """Serialize a RegressionReport into a clean Markdown report."""
    lines = [
        f"# MinionProbe Regression Report — {report.suite_name}",
        "",
        f"- **Generated:** {report.generated_at}",
        f"- **Provider / Model:** `{report.provider}` / `{report.model}`",
        f"- **OpenMinion SDK:** `{report.openminion_version}`",
        f"- **Python:** `{report.python_version}`",
        f"- **Result:** **{report.passed_cases}/{report.total_cases} passed** ({report.total_duration_ms:.0f} ms)",
        f"- **JSONL Trace:** `{report.trace_path or 'n/a'}`",
        "",
        "| Case ID | Category | Result | Duration (ms) | Tools / Approvals / Notes |",
        "|---|---|---|---:|---|",
    ]
    for case in report.cases:
        badge = "PASS" if case.passed else "FAIL"
        notes: list[str] = []
        for s in case.steps:
            if s.failures:
                notes.append(f"step {s.step_index} FAIL: {'; '.join(s.failures)}")
            elif s.error_type:
                notes.append(f"step {s.step_index}: expected {s.error_type}")
            else:
                parts = []
                if s.tools_invoked:
                    parts.append("tools=" + ",".join(s.tools_invoked))
                if s.approvals_requested:
                    parts.append(
                        "approvals=" + ",".join(str(a["approved"]) for a in s.approvals_requested)
                    )
                notes.append(f"step {s.step_index} ok" + (f" ({'; '.join(parts)})" if parts else ""))
        lines.append(
            f"| `{case.id}` | `{case.category}` | **{badge}** | {case.duration_ms:.1f} | {' <br> '.join(notes)} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_report_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
