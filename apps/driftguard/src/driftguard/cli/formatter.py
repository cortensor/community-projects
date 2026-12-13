"""Modern monochrome-minimalist Rich terminal renderer for DriftGuard CLI."""

from __future__ import annotations

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from driftguard.diagnostics.trace_recorder import RunTraceSummary
from driftguard.domain.models import ClaimKind, DriftAuditReport
from driftguard.tools.patch_export_tool import _safe_bundle_stem

_KIND_LABELS = {
    ClaimKind.REPO_PATH.value: "Missing File",
    ClaimKind.CLI_COMMAND.value: "Broken Command",
    ClaimKind.PYTHON_IMPORT.value: "Removed Code",
}


def _target_width(console: Console) -> int:
    return max(72, min(console.width or 96, 96))


def render_blocks_table(blocks: list[tuple[str, str]], console: Console) -> None:
    """Render the 10 OpenMinion 0.1.26 building blocks in a crisp fixed-width table."""
    width = _target_width(console)
    table = Table(
        title="DriftGuard | OpenMinion 0.1.26 Building Blocks",
        title_style="bold white",
        box=box.ROUNDED,
        border_style="bright_black",
        header_style="bold white",
        width=width,
        show_lines=False,
        padding=(0, 1),
    )
    table.add_column("#", style="dim", width=3, justify="right")
    table.add_column("Building Block", style="bold white", width=23)
    table.add_column("OpenMinion 0.1.26 Surface", style="white", width=52, overflow="fold")
    table.add_column("Status", style="bold white", justify="right", no_wrap=True)

    for idx, (name, surface) in enumerate(blocks, start=1):
        table.add_row(str(idx), name, surface, "[black on white] READY [/]")

    console.print()
    console.print(table)
    console.print()


def _format_diff_preview(unified_diff: str) -> Text:
    text = Text()
    for line in unified_diff.splitlines()[:18]:
        if line.startswith("+") and not line.startswith("+++"):
            text.append(line + "\n", style="bold white on grey23")
        elif line.startswith("-") and not line.startswith("---"):
            text.append(line + "\n", style="dim strike")
        elif line.startswith(("@@", "---", "+++")):
            text.append(line + "\n", style="bold bright_black")
        else:
            text.append(line + "\n", style="dim")
    return text


def _build_kpi_bar(report: DriftAuditReport, trace: RunTraceSummary, width: int) -> Table:
    kpi = Table(
        box=box.ROUNDED,
        border_style="bright_black",
        show_header=False,
        width=width,
        padding=(0, 2),
        expand=True,
    )
    for _ in range(4):
        kpi.add_column(justify="center", ratio=1)
    seconds = f"{trace.duration_ms / 1000.0:.1f}s"
    kpi.add_row(
        f"[dim]CLAIMS CHECKED[/]\n[bold white]{report.total_claims_scanned}[/]",
        f"[dim]DRIFTS FOUND[/]\n[bold white]{len(report.findings)}[/]",
        f"[dim]SAFE PATCHES[/]\n[bold white]{len(report.patches)}[/]",
        f"[dim]SPEED[/]\n[bold white]{seconds}[/]",
    )
    return kpi


def render_audit_report(
    report: DriftAuditReport,
    trace: RunTraceSummary,
    output_dir: str,
    approval_mode: str,
    console: Console,
) -> None:
    """Render a sleek 96-column monochrome audit report with KPI bar, cards, and diff preview."""
    width = _target_width(console)
    llm_calls = trace.stats.get("llm_calls", 0)

    meta = Table.grid(padding=(0, 2))
    meta.add_column(style="dim", no_wrap=True)
    meta.add_column(style="white", overflow="fold")
    meta.add_row("Repository", f"[bold white]{report.repo_name}[/]")
    meta.add_row("Mode / Model", f"{trace.mode} ({report.provider_used} / {trace.model})")
    meta.add_row("Telemetry", f"{llm_calls} LLM calls | {trace.stream_event_count} stream events")
    meta.add_row("Artifacts Dir", output_dir)

    console.print()
    console.print(
        Panel(
            meta,
            title="[black on white] DRIFTGUARD [/]  [bold white]DriftGuard Audit Report[/]",
            subtitle="[dim]OpenMinion 0.1.26 | Read-Only Verification[/]",
            box=box.ROUNDED,
            border_style="white",
            width=width,
            padding=(1, 2),
        )
    )
    console.print(_build_kpi_bar(report, trace, width))

    if report.findings:
        for idx, finding in enumerate(report.findings, start=1):
            kind = _KIND_LABELS.get(finding.claim.kind.value, finding.claim.kind.value)
            loc = f"{finding.claim.source_file}:{finding.claim.line_number}"
            sev = finding.severity.upper()
            sev_badge = f"[black on white] {sev} [/]" if sev == "HIGH" else f"[bold white on grey23] {sev} [/]"

            card = Table.grid(padding=(0, 2))
            card.add_column(style="dim", no_wrap=True)
            card.add_column(style="white", overflow="fold")
            card.add_row("Docs say", finding.claim.raw_text)
            card.add_row("Actual code", f"[bold white]{finding.evidence.actual}[/]")
            card.add_row("Fix", finding.suggested_fix or finding.explanation)

            console.print(
                Panel(
                    card,
                    title=f"[bold white][{idx}] {kind}[/]  [dim]|[/]  [white]{loc}[/]",
                    subtitle=sev_badge,
                    subtitle_align="right",
                    box=box.ROUNDED,
                    border_style="bright_black",
                    width=width,
                    padding=(0, 2),
                )
            )
    else:
        console.print(
            Panel(
                "[bold white]Clean[/]  All checked documentation matches the codebase.",
                box=box.ROUNDED,
                border_style="bright_black",
                width=width,
                padding=(0, 2),
            )
        )

    if report.patches:
        lines = [f"[bold white]{len(report.patches)} safe .diff proposal(s) generated[/] [dim](originals untouched)[/]"]
        for patch in report.patches:
            stem = _safe_bundle_stem(patch.target_file, patch.unified_diff)
            lines.append(f"  -> {patch.target_file}  [dim](.driftguard/patches/{stem}.diff)[/]")
        console.print(
            Panel(
                "\n".join(lines),
                title="[bold white]Safe Fix Bundles[/]",
                box=box.ROUNDED,
                border_style="white",
                width=width,
                padding=(0, 2),
            )
        )
        console.print(
            Panel(
                _format_diff_preview(report.patches[0].unified_diff),
                title=f"[bold white]Diff Preview: {report.patches[0].target_file}[/]",
                box=box.ROUNDED,
                border_style="bright_black",
                width=width,
                padding=(0, 2),
            )
        )
    elif approval_mode == "deny" and report.findings:
        console.print(
            Panel(
                "[bold white]Protected (approval=deny)[/]  Original files untouched. Run with [white]--approval allow_once[/] for .diff bundles.",
                box=box.ROUNDED,
                border_style="bright_black",
                width=width,
                padding=(0, 2),
            )
        )
    else:
        console.print(f"[dim]Patch status: No .diff bundles written (approval={approval_mode}).[/]")
    console.print()
