"""Export redacted JSON reports, trace metrics, and Hackathon Markdown evidence."""

from __future__ import annotations

import json
from pathlib import Path

from driftguard.diagnostics.secret_redactor import redact_payload, redact_text
from driftguard.diagnostics.trace_recorder import RunTraceSummary
from driftguard.domain.models import DriftAuditReport

_ALL_SDK_BLOCKS = [
    ("Agent Execution & Forced Tools", "Agent(tools=..., forced_tools=[...])"),
    ("Models & Provider Switching", "Agent(config_path=..., agent_id=..., model=...)"),
    ("Structured Tools", "@tool(min_scope='READ_ONLY', idempotent=True)"),
    ("Permissions & Human Approval", "approval_callback & policy_confirmation_prompt"),
    ("Durable Sessions & Resume", "session_id, thread_id & resume=True"),
    ("Portable Memory", "openminion.modules.memory.portability (MemoryBundle)"),
    ("Skills / Prompt Pack", "skills/drift-auditor/SKILL.md"),
    ("Bounded Delegation", "subagent(...) & Handoff(target=...)"),
    ("Typed Structured Output", "output_type=DriftAuditReport"),
    ("Diagnostics & Telemetry", "AgentRunResult.stats & run_stream(on_delta=...)"),
]


def _render_report_markdown(report: DriftAuditReport, trace: RunTraceSummary) -> str:
    lines = [
        f"# DriftGuard Audit Report: {report.repo_name}",
        "",
        f"- **Session ID:** `{report.session_id}`",
        f"- **Mode / Provider:** `{trace.mode}` · `{report.provider_used}` (`{trace.model}`)",
        f"- **Claims Scanned:** `{report.total_claims_scanned}`",
        f"- **Drifts Detected:** `{len(report.findings)}`",
        f"- **Patch Bundles Drafted:** `{len(report.patches)}`",
        f"- **Duration:** `{trace.duration_ms} ms`",
        "",
        "## Findings",
        "",
    ]
    if not report.findings:
        lines.append("No documentation drift detected.")
    else:
        lines.extend(
            [
                "| File | Line | Kind | Claim | Observed Reality | Severity |",
                "| :--- | :---: | :--- | :--- | :--- | :---: |",
            ]
        )
        for item in report.findings:
            c = item.claim
            e = item.evidence
            raw_cell = c.raw_text.replace("|", "\\|")
            actual_cell = e.actual.replace("|", "\\|")
            lines.append(
                f"| `{c.source_file}` | {c.line_number} | `{c.kind.value}` | `{raw_cell}` | {actual_cell} | {item.severity} |"
            )

    if report.patches:
        lines.extend(["", "## Proposed Patch Bundles", ""])
        for patch in report.patches:
            lines.append(f"- `{patch.target_file}`: {patch.rationale}")

    if report.sdk_observations:
        lines.extend(["", "## OpenMinion SDK Observations", ""])
        for obs in report.sdk_observations:
            lines.append(f"- {obs}")

    return redact_text("\n".join(lines) + "\n")


def render_building_blocks_markdown(trace: RunTraceSummary) -> str:
    """Render structured OpenMinion 0.1.26 building-blocks coverage table."""
    exercised = set(trace.blocks_exercised)
    lines = [
        "# OpenMinion 0.1.26 Building Blocks Tested",
        "",
        f"Latest trace mode: `{trace.mode}` (`{trace.provider}` / `{trace.model}`, `{trace.duration_ms} ms`).",
        "",
        "| Building Block | OpenMinion Surface | Exercised |",
        "| :--- | :--- | :---: |",
    ]
    for name, surface in _ALL_SDK_BLOCKS:
        mark = "Tested" if name in exercised else "Pending live run"
        lines.append(f"| **{name}** | `{surface}` | {mark} |")
    if trace.observations:
        lines.extend(["", "## Recorded Observations", ""])
        for note in trace.observations:
            lines.append(f"- {note}")
    return redact_text("\n".join(lines) + "\n")


def write_audit_artifacts(
    output_dir: str | Path,
    report: DriftAuditReport,
    trace: RunTraceSummary,
) -> dict[str, str]:
    """Write redacted JSON report, trace metrics, and Markdown summaries."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    report_json_path = out / "audit-report.json"
    trace_json_path = out / "trace-metrics.json"
    report_md_path = out / "audit-report.md"

    report_json_path.write_text(
        json.dumps(redact_payload(report.model_dump(mode="json")), indent=2),
        encoding="utf-8",
    )
    trace_json_path.write_text(
        json.dumps(redact_payload(trace.model_dump(mode="json")), indent=2),
        encoding="utf-8",
    )
    report_md_path.write_text(_render_report_markdown(report, trace), encoding="utf-8")

    return {
        "report_json": str(report_json_path),
        "trace_json": str(trace_json_path),
        "report_md": str(report_md_path),
    }
