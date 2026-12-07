"""Unit tests for TraceVault bidirectional compaction & reverse claim-grounding audit."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from cronproof_minion.models import IncidentVerdict, ProbeSnapshot, ProbeTarget
from cronproof_minion.proofcron_engine import ReceiptLedger, evaluate_invariants
from cronproof_minion.tracevault_engine import (
    audit_handoff_grounding,
    build_hallucinated_verdict,
)


def _silent_failure_bundle(tmp_path: Path):
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = ProbeTarget(
        name="router-silent",
        url="http://127.0.0.1:9999/health/silent-failure",
        expected_status=200,
        required_json_keys=["status", "miners", "updated_at"],
    )
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=True,
        head_status=200,
        get_ok=True,
        get_status=200,
        latency_ms=42,
        content_type="text/plain",
        body_bytes=4,
        body_sha256="a" * 64,
        body_preview="OK\r\n",
        parsed_json=None,
    )
    inv = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="b" * 64, now_utc=now
    )
    ledger = ReceiptLedger(tmp_path / "l.jsonl", signing_key="test-key")
    rcpt = ledger.append(
        run_id="run_silent", snapshot=snap, report=inv, verdict_status="silent_failure"
    )
    return snap, inv, rcpt


def test_grounded_silent_failure_verdict_passes_with_zero_findings(tmp_path: Path) -> None:
    snap, inv, rcpt = _silent_failure_bundle(tmp_path)
    prefix = rcpt.receipt_hash[:12]
    verdict = IncidentVerdict(
        status="silent_failure",
        severity="critical",
        root_cause=(
            "Endpoint returned HTTP 200 text/plain 'OK', failing valid_json_object, "
            "required_json_keys, and freshness_sla."
        ),
        recommended_action="Quarantine endpoint and page on-call.",
        handoff_summary=(
            f"SILENT FAILURE on HTTP 200: failed valid_json_object, required_json_keys, "
            f"freshness_sla. Receipt {prefix}."
        ),
        evidence_citations=[
            "HTTP 200",
            f"receipt:{prefix}",
            "failed:valid_json_object,required_json_keys,freshness_sla",
        ],
        receipt_hash_prefix=prefix,
    )
    audit = audit_handoff_grounding(
        probe=snap, invariants=inv, receipt=rcpt, verdict=verdict
    )
    assert audit.passed is True
    assert audit.forward_drops == 0
    assert audit.reverse_ungrounded_claims == 0
    assert audit.facts_preserved == audit.total_facts_checked
    assert audit.findings == []


def test_hallucinated_healthy_verdict_caught_bidirectionally(tmp_path: Path) -> None:
    snap, inv, rcpt = _silent_failure_bundle(tmp_path)
    fake_verdict = build_hallucinated_verdict(rcpt)
    audit = audit_handoff_grounding(
        probe=snap, invariants=inv, receipt=rcpt, verdict=fake_verdict
    )
    assert audit.passed is False
    assert audit.forward_drops >= 3
    assert audit.reverse_ungrounded_claims >= 4
    claims = [f.claim_or_fact for f in audit.findings]
    assert "verdict.status=healthy" in claims
    assert "receipt_hash_prefix=deadbeef0000" in claims


def test_fabricated_http_status_and_fabricated_hex_digest_caught(tmp_path: Path) -> None:
    snap, inv, rcpt = _silent_failure_bundle(tmp_path)
    prefix = rcpt.receipt_hash[:12]
    verdict = IncidentVerdict(
        status="silent_failure",
        severity="high",
        root_cause="Endpoint returned HTTP 503 after HTTP 200 non-json response.",
        recommended_action="Investigate proxy.",
        handoff_summary=(
            f"Silent failure on HTTP 200 (failed valid_json_object, required_json_keys, "
            f"freshness_sla); bogus digest cafebabef00d; receipt {prefix}."
        ),
        evidence_citations=["HTTP 200", "HTTP 503", f"receipt:{prefix}"],
        receipt_hash_prefix=prefix,
    )
    audit = audit_handoff_grounding(
        probe=snap, invariants=inv, receipt=rcpt, verdict=verdict
    )
    assert audit.passed is False
    assert audit.reverse_ungrounded_claims >= 2
    claims = [f.claim_or_fact for f in audit.findings]
    assert "HTTP 503" in claims
    assert "hash:cafebabef00d" in claims


def test_false_alarm_verdict_when_all_invariants_passed_is_caught(tmp_path: Path) -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = ProbeTarget(
        name="router-ok",
        url="http://127.0.0.1:9999/health/healthy",
        expected_status=200,
        required_json_keys=["status", "miners", "updated_at"],
    )
    payload = {"status": "ok", "miners": 12, "updated_at": now.isoformat()}
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=True,
        head_status=200,
        get_ok=True,
        get_status=200,
        latency_ms=30,
        content_type="application/json",
        body_bytes=64,
        body_sha256="c" * 64,
        body_preview='{"status":"ok","miners":12}',
        parsed_json=payload,
    )
    inv = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="d" * 64, now_utc=now
    )
    ledger = ReceiptLedger(tmp_path / "l2.jsonl", signing_key="test-key")
    rcpt = ledger.append(
        run_id="run_ok", snapshot=snap, report=inv, verdict_status="healthy"
    )
    prefix = rcpt.receipt_hash[:12]
    verdict = IncidentVerdict(
        status="critical",
        severity="critical",
        root_cause="Endpoint HTTP 200 outage",
        recommended_action="Page now",
        handoff_summary=f"Critical outage on HTTP 200 receipt {prefix}.",
        evidence_citations=["HTTP 200", f"receipt:{prefix}"],
        receipt_hash_prefix=prefix,
    )
    audit = audit_handoff_grounding(
        probe=snap, invariants=inv, receipt=rcpt, verdict=verdict
    )
    assert audit.passed is False
    assert any(f.claim_or_fact == "verdict.status=critical" for f in audit.findings)
