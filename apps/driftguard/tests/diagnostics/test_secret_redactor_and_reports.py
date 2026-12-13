"""Tests for credential redaction and Hackathon report artifact writing."""

import json
from pathlib import Path

from driftguard.diagnostics.hackathon_report_writer import (
    render_building_blocks_markdown,
    write_audit_artifacts,
)
from driftguard.diagnostics.secret_redactor import redact_payload, redact_text
from driftguard.diagnostics.trace_recorder import RunTraceSummary, TraceRecorder
from driftguard.domain.models import Claim, ClaimKind, DriftAuditReport, DriftFinding, EvidenceRecord, VerdictStatus


def test_redacts_api_keys_and_env_secrets(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyCustomDemoSecretValue123456")
    raw = "key=sk-testsecretkey123456 auth='Bearer supersecretjwt.token.val' env=AIzaSyCustomDemoSecretValue123456"
    redacted = redact_text(raw)
    assert "sk-testsecretkey123456" not in redacted
    assert "supersecretjwt" not in redacted
    assert "AIzaSyCustomDemoSecretValue123456" not in redacted
    assert "[REDACTED]" in redacted

    nested = redact_payload({"nested": ["ghp_1234567890abcdefghij123456"], "ok": 42})
    assert nested == {"nested": ["[REDACTED]"], "ok": 42}


def test_writes_redacted_reports_and_captures_stream_deltas(tmp_path: Path) -> None:
    recorder = TraceRecorder("sess-1", "gemini", "gemini-2.5-flash", "live")
    recorder.on_delta({"kind": "tool_start", "tool": "scan_markdown_claims"})
    recorder.on_delta({"kind": "token"})
    recorder.record_block("Diagnostics & Telemetry")
    recorder.record_error("Bearer secret_token_123456789 failed")
    trace: RunTraceSummary = recorder.finalize()

    assert trace.stream_event_count == 2
    assert trace.stream_event_kinds == {"tool_start": 1, "token": 1}
    assert "secret_token_123456789" not in trace.errors[0]

    report = DriftAuditReport(
        repo_name="sample",
        session_id="sess-1",
        provider_used="gemini",
        total_claims_scanned=1,
        findings=[
            DriftFinding(
                claim=Claim(
                    claim_id="c1",
                    kind=ClaimKind.CLI_COMMAND,
                    source_file="docs/quickstart.md",
                    line_number=10,
                    raw_text="samplecli inspect demo --bad",
                    tokens=["samplecli", "inspect", "demo", "--bad"],
                ),
                evidence=EvidenceRecord(
                    claim_id="c1",
                    status=VerdictStatus.DRIFT,
                    expected="samplecli inspect demo --bad",
                    actual="Unknown flag(s): --bad",
                    verifier_tool="verify_cli_command",
                ),
                severity="high",
                explanation="Mismatch at line 10",
            )
        ],
    )
    paths = write_audit_artifacts(tmp_path, report, trace)
    assert Path(paths["report_json"]).is_file()
    assert Path(paths["trace_json"]).is_file()
    md_text = Path(paths["report_md"]).read_text(encoding="utf-8")
    assert "docs/quickstart.md" in md_text
    assert "--bad" in md_text

    saved_trace = json.loads(Path(paths["trace_json"]).read_text(encoding="utf-8"))
    assert "secret_token_123456789" not in json.dumps(saved_trace)
    assert "Tested" in render_building_blocks_markdown(trace)
