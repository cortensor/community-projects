"""Unit tests for EvidenceLedger, SQLite AuditStore, and strict report grounding."""

from __future__ import annotations

from pathlib import Path

import pytest

from runbook_sentinel.evidence import AuditStore, EvidenceLedger
from runbook_sentinel.grounding import (
    build_deterministic_fallback_report,
    extract_report_from_text,
    render_markdown_report,
    strip_agent_speaker_prefix,
    verify_report_grounding,
)
from runbook_sentinel.models import RemediationAction, TriageReport


def test_strip_speaker_prefix_and_extract_json() -> None:
    raw = '{"verdict":"WARN","summary":"ok","root_causes":[],"remediations":[],"verified_by_subagent":false,"grounded":true,"fallback_used":false}'
    prefixed = f"RunbookSentinel: {raw}"
    assert strip_agent_speaker_prefix(prefixed) == raw
    parsed = extract_report_from_text(f"Result below:\n{prefixed}")
    assert parsed is not None
    assert parsed.verdict == "WARN"
    assert extract_report_from_text("no json object here") is None


def test_verify_report_grounding_rejects_fabrications_and_accepts_verified() -> None:
    ledger = EvidenceLedger()
    e1 = ledger.record(
        tool_name="inspect_git_history",
        arguments={"repo_path": "."},
        payload={"head_sha": "abc1234", "risk_flags": ["dirty_working_tree:1"]},
    )
    e2 = ledger.record(
        tool_name="verify_runbook_commands",
        arguments={"doc_file": "README.md"},
        payload={"missing_paths": ["scripts/deploy.py"], "missing_env_examples": ["CORTENSOR_API_KEY"]},
    )

    # Idempotent deduplication on identical tool output
    e1_dup = ledger.record(
        tool_name="inspect_git_history",
        arguments={"repo_path": "."},
        payload={"head_sha": "abc1234", "risk_flags": ["dirty_working_tree:1"]},
    )
    assert e1_dup.evidence_id == e1.evidence_id
    assert len(ledger.entries) == 2

    fabricated = TriageReport(
        verdict="BLOCK",
        summary="Failed at deadbeef99 because FAKE_UNOBSERVED_KEY is missing.",
        root_causes=["Commit deadbeef99 broke gateway"],
        remediations=[
            RemediationAction(
                priority="P0",
                title="Fix missing env",
                target="FAKE_UNOBSERVED_KEY",
                rationale="Broken",
                evidence_ref="ev-999-missing",
            )
        ],
    )
    bad = verify_report_grounding(fabricated, ledger)
    assert bad.passed is False
    assert "unknown_evidence_ref:ev-999-missing" in bad.reasons
    assert "unobserved_commit_sha:deadbeef99" in bad.reasons
    assert "unobserved_identifier:FAKE_UNOBSERVED_KEY" in bad.reasons

    grounded = TriageReport(
        verdict="WARN",
        summary="Observed abc1234 and missing CORTENSOR_API_KEY in .env.example.",
        root_causes=["Missing scripts/deploy.py referenced in README.md"],
        remediations=[
            RemediationAction(
                priority="P1",
                title="Add CORTENSOR_API_KEY to .env.example",
                target=".env.example",
                rationale="Observed missing_env_examples for CORTENSOR_API_KEY.",
                evidence_ref=e2.evidence_id,
            )
        ],
    )
    good = verify_report_grounding(grounded, ledger)
    assert good.passed is True
    assert good.reasons == []


def test_deterministic_fallback_and_markdown_render_handles_redacted_fields() -> None:
    ledger = EvidenceLedger()
    ledger.record(
        tool_name="triage_ci_log",
        arguments={"log_path": "ci.log"},
        payload={
            "findings": [
                {
                    "category": "provider_or_gateway_error",
                    "severity": "critical",
                    "signature": "401",
                    "line_number": 3,
                    "file_path": "ci.log",
                    "excerpt": "HTTP 401 unauthorized",
                }
            ],
            "exposure_alerts": "[REDACTED]",
        },
    )
    report = build_deterministic_fallback_report(ledger, verified_by_subagent=True, fallback_used=True)
    assert report.verdict == "BLOCK"
    assert report.verified_by_subagent is True
    assert report.fallback_used is True
    md = render_markdown_report(report, ledger, session_id="sess-1", run_id="run-1")
    assert "# Runbook Sentinel Triage Report" in md
    assert "**Verdict:** `BLOCK`" in md
    assert "## Evidence Ledger" in md


def test_audit_store_idempotency_and_conflict(tmp_path: Path) -> None:
    store = AuditStore(tmp_path / "state.db")
    first = store.create_or_get(request_id="req-1", repo_path="/repo/a", session_id="sess-a")
    again = store.create_or_get(request_id="req-1", repo_path="/repo/a", session_id="sess-b")
    assert again.session_id == first.session_id == "sess-a"

    with pytest.raises(ValueError, match="already belongs to repo"):
        store.create_or_get(request_id="req-1", repo_path="/repo/other", session_id="sess-c")

    done = store.complete(
        "req-1",
        run_id="run-123",
        result_id="res-123",
        verdict="WARN",
        report_path="/tmp/remediation_report.md",
        evidence_digest="abc",
    )
    assert done.status == "completed"
    assert done.verdict == "WARN"
