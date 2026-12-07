"""Unit tests for ProofCron pre-run commitment, deterministic invariants, and signed receipt ledger."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cronproof_minion.models import ProbeSnapshot, ProbeTarget
from cronproof_minion.proofcron_engine import (
    GENESIS_HASH,
    ReceiptLedger,
    compute_pre_run_commitment,
    evaluate_invariants,
)


def _target() -> ProbeTarget:
    return ProbeTarget(
        name="cortensor-router-prod",
        url="https://router.example.invalid/health",
        expected_status=200,
        required_json_keys=["status", "miners", "updated_at"],
        max_latency_ms=3000,
        max_age_seconds=3600,
        allow_private_hosts=False,
    )


def _healthy_snapshot(now: datetime) -> ProbeSnapshot:
    payload = {"status": "ok", "miners": 12, "updated_at": now.isoformat()}
    raw = json.dumps(payload)
    return ProbeSnapshot(
        url="https://router.example.invalid/health",
        head_ok=True,
        head_status=200,
        head_content_length=len(raw),
        get_ok=True,
        get_status=200,
        latency_ms=120,
        content_type="application/json",
        body_bytes=len(raw),
        body_sha256="a" * 64,
        body_preview=raw,
        parsed_json=payload,
    )


def test_pre_run_commitment_is_deterministic_and_input_sensitive() -> None:
    target = _target()
    c1 = compute_pre_run_commitment(
        target, run_id="run_1", scheduled_at_utc="2026-12-07T00:00:00+00:00"
    )
    c2 = compute_pre_run_commitment(
        target, run_id="run_1", scheduled_at_utc="2026-12-07T00:00:00+00:00"
    )
    c3 = compute_pre_run_commitment(
        target, run_id="run_2", scheduled_at_utc="2026-12-07T00:00:00+00:00"
    )
    assert c1 == c2
    assert len(c1) == 64
    assert c1 != c3


def test_evaluate_invariants_healthy_passes() -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = _target()
    snap = _healthy_snapshot(now)
    report = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="f" * 64, now_utc=now
    )
    assert report.all_passed is True
    assert report.silent_failure_detected is False
    assert report.retryable is False
    assert report.failed_invariants == []


def test_evaluate_invariants_detects_http_200_text_plain_ok_silent_failure() -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = _target()
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=True,
        head_status=200,
        get_ok=True,
        get_status=200,
        latency_ms=80,
        content_type="text/plain",
        body_bytes=4,
        body_sha256="b" * 64,
        body_preview="OK\r\n",
        parsed_json=None,
    )
    report = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="e" * 64, now_utc=now
    )
    assert report.all_passed is False
    assert report.silent_failure_detected is True
    assert report.retryable is False
    assert "valid_json_object" in report.failed_invariants
    assert "required_json_keys" in report.failed_invariants
    assert "freshness_sla" in report.failed_invariants


def test_evaluate_invariants_detects_http_200_empty_json_stub_silent_failure() -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = _target()
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=True,
        head_status=200,
        get_ok=True,
        get_status=200,
        latency_ms=45,
        content_type="application/json",
        body_bytes=2,
        body_sha256="c" * 64,
        body_preview="{}",
        parsed_json={},
    )
    report = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="d" * 64, now_utc=now
    )
    assert report.all_passed is False
    assert report.silent_failure_detected is True
    assert "non_empty_body" in report.failed_invariants
    assert "required_json_keys" in report.failed_invariants


def test_evaluate_invariants_detects_stale_payload_and_advisory_head_fault() -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    stale_ts = (now - timedelta(hours=72)).isoformat()
    target = _target()
    payload = {"status": "ok", "miners": 4, "updated_at": stale_ts}
    raw = json.dumps(payload)
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=False,
        head_status=None,
        head_error="OpenMinion #1025 fetch.head ValueError: invalid literal for int()",
        get_ok=True,
        get_status=200,
        latency_ms=95,
        content_type="application/json",
        body_bytes=len(raw),
        body_sha256="1" * 64,
        body_preview=raw,
        parsed_json=payload,
    )
    report = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="2" * 64, now_utc=now
    )
    assert report.all_passed is False
    assert report.silent_failure_detected is True
    assert "freshness_sla" in report.failed_invariants
    assert "head_probe_hygiene" in report.failed_invariants


def test_evaluate_invariants_marks_http_429_as_retryable() -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = _target()
    snap = ProbeSnapshot(
        url=target.url,
        head_ok=False,
        head_status=429,
        get_ok=False,
        get_status=429,
        latency_ms=60,
        content_type="application/json",
        body_bytes=0,
        body_sha256="",
        body_preview="HTTP 429 rate limited",
        parsed_json=None,
    )
    report = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="3" * 64, now_utc=now
    )
    assert report.all_passed is False
    assert report.silent_failure_detected is False
    assert report.retryable is True
    assert "http_status_match" in report.failed_invariants


def test_receipt_ledger_hash_chain_hmac_and_tamper_detection(tmp_path: Path) -> None:
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    target = _target()
    snap = _healthy_snapshot(now)
    inv = evaluate_invariants(
        target, snap, pre_run_commitment_sha256="4" * 64, now_utc=now
    )

    ledger_path = tmp_path / "ledger.jsonl"
    ledger = ReceiptLedger(ledger_path, signing_key="unit-test-secret-key")
    r1 = ledger.append(run_id="run_a", snapshot=snap, report=inv, verdict_status="healthy")
    r2 = ledger.append(run_id="run_b", snapshot=snap, report=inv, verdict_status="healthy")

    assert r1.previous_receipt_hash == GENESIS_HASH
    assert r2.previous_receipt_hash == r1.receipt_hash

    ok, count, errors = ledger.verify()
    assert ok is True
    assert count == 2
    assert errors == []

    # Wrong signing key fails HMAC verification
    wrong_key_ledger = ReceiptLedger(ledger_path, signing_key="wrong-key")
    ok_bad, count_bad, errors_bad = wrong_key_ledger.verify()
    assert ok_bad is False
    assert count_bad == 2
    assert any("HMAC-SHA256" in err for err in errors_bad)

    # Tampering with persisted ledger breaks receipt_hash integrity
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["verdict_status"] = "silent_failure"
    lines[0] = json.dumps(tampered)
    ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok_tampered, _, errors_tampered = ledger.verify()
    assert ok_tampered is False
    assert any("tampering detected" in err for err in errors_tampered)
