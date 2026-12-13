"""Markdown pre-mortem report and JSON SDK stress-test dossier generator."""

from __future__ import annotations

import json
from pathlib import Path

from premortem_minion.models import PreMortemRunSummary
from premortem_minion.security import redact_secrets
from premortem_minion.telemetry import SDKTelemetryRecorder


def render_premortem_markdown(
    summary: PreMortemRunSummary,
    telemetry: SDKTelemetryRecorder,
) -> str:
    """Render a blameless pre-mortem report with before/after chaos scorecard."""
    before = summary.before_evidence
    after = summary.after_verification
    t_sum = telemetry.summary()

    before_by_id = {r.scenario_id: r for r in before.results}
    after_by_id = {r.scenario_id: r for r in after.results}

    rows: list[str] = []
    for scenario in summary.attack_plan.scenarios:
        b = before_by_id.get(scenario.id)
        a = after_by_id.get(scenario.id)
        b_status = (
            f"EXPLOITED ({b.status_codes})" if b and b.vulnerable else f"SAFE ({b.status_codes if b else []})"
        )
        a_status = (
            f"FIXED ({a.status_codes})" if a and not a.vulnerable else f"FAILED ({a.status_codes if a else []})"
        )
        rows.append(
            f"| `{scenario.id}` | {scenario.title} | `{scenario.method} {scenario.endpoint}` | {b_status} | {a_status} |"
        )

    proof_blocks: list[str] = []
    for res in before.results:
        sample = res.response_samples[0] if res.response_samples else ""
        proof_blocks.append(
            "\n".join(
                [
                    f"### `{res.scenario_id}` — {res.title}",
                    f"- **Endpoint:** `{res.endpoint}` (concurrency=`{res.concurrency}`)",
                    f"- **Before Patch:** `{res.status_codes}` — {res.failure_summary}",
                    f"- **Sample Response:** `{sample[:220]}`",
                ]
            )
        )

    friction_lines: list[str] = []
    for event in telemetry.events:
        if event.category == "sdk_friction":
            friction_lines.append(
                f"- **{event.name}** (`{event.status}`): {event.details.get('observation', '')} "
                f"*Workaround:* {event.details.get('workaround', '')}"
            )

    md = "\n".join(
        [
            "# PreMortemMinion — Automated Chaos Pre-Mortem Report",
            "",
            f"- **Run ID:** `{summary.run_id}`",
            f"- **Target Service:** {summary.attack_plan.target_service}",
            f"- **OpenMinion SDK Version:** `{summary.sdk_version}`",
            f"- **Provider Mode:** `{summary.provider}` | **Transport:** `{summary.transport_mode}`",
            "",
            "## Executive Scorecard",
            "",
            f"**Result:** `{before.vulnerabilities_found} vulnerabilities exploited -> {after.vulnerabilities_remaining} remaining after patch`",
            "",
            "| Scenario ID | Attack | Endpoint | Before Patch | After Patch |",
            "| :--- | :--- | :--- | :--- | :--- |",
            *rows,
            "",
            "## Applied Remediation",
            "",
            summary.patch_proposal.summary,
            "",
            f"- **Target File:** `{summary.patch_proposal.target_file}`",
            f"- **Patched Bugs:** {', '.join(f'`{b}`' for b in summary.patch_proposal.patched_bugs)}",
            f"- **Re-verification Passed:** `{after.passed}`",
            "",
            "## Reproducible Crash & Race Proofs (Pre-Patch)",
            "",
            *proof_blocks,
            "",
            "## OpenMinion 0.1 SDK Building-Block Telemetry",
            "",
            f"- **Tool Calls:** {t_sum['tool_calls']}",
            f"- **Approvals Granted / Denied:** {t_sum['approvals_granted']} / {t_sum['approvals_denied']}",
            f"- **MemoryBundle Operations:** {t_sum['memory_ops']}",
            f"- **Subagent Handoffs:** {t_sum['subagent_handoffs']}",
            f"- **SDK Friction Findings Logged:** {t_sum['sdk_friction_findings']}",
            "",
            "### Observed SDK Findings",
            "",
            *(friction_lines or ["- None logged."]),
            "",
            "## Security Controls Enforced",
            "",
            "- Strict sandbox path resolution (`resolve()` + `is_relative_to()` + extension allow-list).",
            "- Loopback-only SSRF guard (`127.0.0.1` / `localhost` only).",
            "- Fail-closed OpenMinion `ApprovalGate` on chaos execution and source patching.",
            "- `ast.parse()` syntax validation before writing any patched Python file.",
            "- Automatic secret redaction across reports and telemetry dossiers.",
            "",
        ]
    )
    return redact_secrets(md)


def generate_reports(
    *,
    summary: PreMortemRunSummary,
    telemetry: SDKTelemetryRecorder,
    output_dir: Path,
) -> tuple[Path, Path]:
    """Write ``PREMORTEM_REPORT.md`` and ``SDK_STRESS_DOSSIER.json`` inside ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "PREMORTEM_REPORT.md"
    dossier_path = output_dir / "SDK_STRESS_DOSSIER.json"

    markdown_text = render_premortem_markdown(summary, telemetry)
    report_path.write_text(markdown_text, encoding="utf-8")

    dossier_payload = {
        "run_id": summary.run_id,
        "provider": summary.provider,
        "transport_mode": summary.transport_mode,
        "before_vulnerabilities": summary.before_evidence.vulnerabilities_found,
        "after_vulnerabilities": summary.after_verification.vulnerabilities_remaining,
        "reverification_passed": summary.after_verification.passed,
        "telemetry": telemetry.to_dossier_payload(),
    }
    raw_json = json.dumps(dossier_payload, indent=2, ensure_ascii=True)
    dossier_path.write_text(redact_secrets(raw_json), encoding="utf-8")
    return report_path, dossier_path

