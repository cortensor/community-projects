"""Evidence grounding checks and deterministic fallback report synthesis."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .evidence import EvidenceLedger
from .models import RemediationAction, TriageReport

_SHORT_SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_ENV_VAR_RE = re.compile(r"\b[A-Z][A-Z0-9_]{3,}\b")


@dataclass(frozen=True)
class GroundingResult:
    """Result of validating a model report against recorded tool evidence."""

    passed: bool
    reasons: list[str]


def strip_agent_speaker_prefix(text: str) -> str:
    """Strip OpenMinion's optional '<agent_name>: ' prefix from reply bodies."""
    stripped = (text or "").strip()
    match = re.match(r"^[A-Za-z0-9_-]+:\s*(\{[\s\S]*)$", stripped)
    if match:
        return match.group(1).strip()
    return stripped


def extract_report_from_text(text: str) -> TriageReport | None:
    """Parse a TriageReport from raw JSON or prose-wrapped JSON output."""
    cleaned = strip_agent_speaker_prefix(text)
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(cleaned):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(cleaned[idx:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            try:
                return TriageReport.model_validate(obj)
            except Exception:
                continue
    return None


def verify_report_grounding(
    report: TriageReport,
    ledger: EvidenceLedger,
) -> GroundingResult:
    """Ensure the model report cites real recorded evidence without fabricating SHAs/env vars."""
    if not ledger.entries:
        return GroundingResult(passed=False, reasons=["no_tool_evidence_recorded"])

    evidence_blob = json.dumps(ledger.summary_payload(), sort_keys=True, default=str)
    reasons: list[str] = []

    known_refs = {entry.evidence_id for entry in ledger.entries}
    for action in report.remediations:
        if action.evidence_ref and action.evidence_ref not in known_refs:
            reasons.append(f"unknown_evidence_ref:{action.evidence_ref}")

    report_text = report.model_dump_json()
    observed_shas = set(_SHORT_SHA_RE.findall(evidence_blob))
    for sha in _SHORT_SHA_RE.findall(report_text):
        if len(sha) >= 7 and not any(
            known.startswith(sha) or sha.startswith(known) for known in observed_shas
        ):
            # Ignore pure decimal numbers matching hex digits like 20261212
            if not sha.isdigit():
                reasons.append(f"unobserved_commit_sha:{sha}")

    allowed_upper_tokens = {
        "BLOCK",
        "WARN",
        "PASS",
        "HEAD",
        "JSON",
        "HTTP",
        "MIT",
        "README",
        "RUNBOOK",
        "PYTEST",
        "OPENAI",
        "OPENMINION",
        "CORTENSOR",
    }
    for env_token in _ENV_VAR_RE.findall(report_text):
        if env_token in allowed_upper_tokens:
            continue
        if env_token not in evidence_blob:
            reasons.append(f"unobserved_identifier:{env_token}")

    return GroundingResult(passed=not reasons, reasons=sorted(set(reasons)))


def build_deterministic_fallback_report(
    ledger: EvidenceLedger,
    *,
    verified_by_subagent: bool = False,
    fallback_used: bool = True,
) -> TriageReport:
    """Synthesize a strictly grounded TriageReport directly from recorded tool outputs."""
    root_causes: list[str] = []
    remediations: list[RemediationAction] = []
    has_critical = False
    has_warning = False

    for entry in ledger.entries:
        payload = entry.payload
        if entry.tool_name == "triage_ci_log":
            raw_findings = payload.get("findings", [])
            findings = raw_findings if isinstance(raw_findings, list) else []
            raw_leaks = payload.get("exposure_alerts", payload.get("secret_warnings", []))
            leaks = raw_leaks if isinstance(raw_leaks, list) else []
            if leaks:
                has_critical = True
                root_causes.append(
                    f"Potential secret leak pattern detected in CI output ({len(leaks)} match(es))."
                )
                first_leak = leaks[0] if isinstance(leaks[0], dict) else {}
                remediations.append(
                    RemediationAction(
                        priority="P0",
                        title="Rotate and redact leaked credential pattern",
                        target=str(first_leak.get("location", "ci.log")),
                        rationale=str(first_leak.get("note", "Secret pattern matched.")),
                        evidence_ref=entry.evidence_id,
                    )
                )
            for finding in findings:
                sev = str(finding.get("severity", "medium"))
                if sev in {"critical", "high"}:
                    has_critical = True
                else:
                    has_warning = True
                sig = str(finding.get("signature", "failure"))
                target = str(finding.get("file_path") or "ci.log")
                root_causes.append(f"CI {finding.get('category', 'error')}: {sig}")
                remediations.append(
                    RemediationAction(
                        priority="P0" if sev == "critical" else "P1",
                        title=f"Fix {sig}",
                        target=target,
                        rationale=str(finding.get("excerpt", "")),
                        evidence_ref=entry.evidence_id,
                    )
                )
        elif entry.tool_name == "verify_runbook_commands":
            missing_paths = payload.get("missing_paths", [])
            missing_envs = payload.get("missing_env_examples", [])
            drift = payload.get("drift_warnings", [])
            if missing_paths or missing_envs or drift:
                has_warning = True
            if missing_paths:
                root_causes.append(
                    f"Runbook references missing repository path(s): {', '.join(missing_paths)}"
                )
                remediations.append(
                    RemediationAction(
                        priority="P1",
                        title="Repair broken runbook script/file references",
                        target=str(payload.get("doc_path", "README.md")),
                        rationale=f"Missing path(s): {', '.join(missing_paths)}",
                        evidence_ref=entry.evidence_id,
                    )
                )
            if missing_envs:
                root_causes.append(
                    f"Environment variable(s) missing from .env.example: {', '.join(missing_envs)}"
                )
                remediations.append(
                    RemediationAction(
                        priority="P2",
                        title="Document required env vars in .env.example",
                        target=".env.example",
                        rationale=f"Missing keys: {', '.join(missing_envs)}",
                        evidence_ref=entry.evidence_id,
                    )
                )
        elif entry.tool_name == "probe_openminion_config":
            warnings = payload.get("warnings", [])
            if warnings:
                has_warning = True
                root_causes.append(
                    f"OpenMinion config readiness warning(s): {', '.join(warnings)}"
                )
                remediations.append(
                    RemediationAction(
                        priority="P1",
                        title="Resolve OpenMinion config readiness warnings",
                        target=str(payload.get("config_path", "agents.json")),
                        rationale="; ".join(warnings),
                        evidence_ref=entry.evidence_id,
                    )
                )
        elif entry.tool_name == "inspect_git_history":
            flags = payload.get("risk_flags", [])
            if any("sensitive" in f or "dotenv" in f for f in flags):
                has_critical = True
            elif flags:
                has_warning = True
            for flag in flags:
                root_causes.append(f"Git workspace risk flag: {flag}")

    verdict: str = "BLOCK" if has_critical else ("WARN" if has_warning else "PASS")
    if not root_causes:
        root_causes.append("All inspected Git, CI, runbook, and config checks passed.")

    return TriageReport(
        verdict=verdict,  # type: ignore[arg-type]
        summary=(
            f"Deterministic triage completed across {len(ledger.entries)} "
            f"evidence record(s); verdict={verdict}."
        ),
        root_causes=root_causes,
        remediations=remediations,
        verified_by_subagent=verified_by_subagent,
        grounded=True,
        fallback_used=fallback_used,
    )


def render_markdown_report(
    report: TriageReport,
    ledger: EvidenceLedger,
    *,
    session_id: str,
    run_id: str,
) -> str:
    """Render a human-readable Markdown remediation report from a grounded TriageReport."""
    lines = [
        "# Runbook Sentinel Triage Report",
        "",
        f"- **Verdict:** `{report.verdict}`",
        f"- **Session ID:** `{session_id}`",
        f"- **Run ID:** `{run_id or 'n/a'}`",
        f"- **Verified by Subagent:** `{report.verified_by_subagent}`",
        f"- **Grounded:** `{report.grounded}`",
        f"- **Deterministic Fallback Used:** `{report.fallback_used}`",
        "",
        "## Summary",
        "",
        report.summary,
        "",
        "## Root Causes",
        "",
    ]
    for cause in report.root_causes:
        lines.append(f"- {cause}")

    lines.extend(["", "## Remediations", ""])
    if report.remediations:
        for action in report.remediations:
            lines.append(
                f"- **[{action.priority}] {action.title}** (`{action.target}`, "
                f"evidence `{action.evidence_ref}`): {action.rationale}"
            )
    else:
        lines.append("- None required.")

    lines.extend(["", "## Evidence Ledger", ""])
    for entry in ledger.entries:
        lines.append(
            f"- `{entry.evidence_id}` | `{entry.tool_name}` | sha256:`{entry.digest}`"
        )
    lines.append("")
    return "\n".join(lines)
