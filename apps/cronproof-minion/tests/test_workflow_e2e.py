"""End-to-end tests driving OpenMinion 0.1.25 CronScheduler + Agent + Handoff + ProofCron + TraceVault."""

from __future__ import annotations

from pathlib import Path

from cronproof_minion.fixtures import LocalFixtureServer
from cronproof_minion.proofcron_engine import ReceiptLedger
from cronproof_minion.workflow import run_scheduled_monitor


def test_e2e_healthy_run_via_cron_scheduler_and_handoff(tmp_path: Path) -> None:
    ledger_path = tmp_path / "e2e_healthy.jsonl"
    with LocalFixtureServer() as srv:
        outcome = run_scheduled_monitor(
            target=srv.target_for("healthy"),
            provider_mode="mock",
            scenario="healthy",
            ledger_path=ledger_path,
        )
    assert outcome.scheduler_run_state == "finished"
    assert outcome.scheduler_attempts == 1
    assert outcome.handoff_occurred is True
    assert outcome.invariants.all_passed is True
    assert outcome.invariants.silent_failure_detected is False
    assert outcome.verdict.status == "healthy"
    assert outcome.grounding_audit.passed is True
    assert outcome.grounding_audit.forward_drops == 0
    assert outcome.grounding_audit.reverse_ungrounded_claims == 0

    ok, count, errors = ReceiptLedger(ledger_path).verify()
    assert ok is True
    assert count == 1
    assert errors == []


def test_e2e_silent_failure_detection_and_grounded_verdict(tmp_path: Path) -> None:
    ledger_path = tmp_path / "e2e_silent.jsonl"
    with LocalFixtureServer() as srv:
        outcome = run_scheduled_monitor(
            target=srv.target_for("silent-failure"),
            provider_mode="mock",
            scenario="silent-failure",
            ledger_path=ledger_path,
        )
    assert outcome.scheduler_run_state == "finished"
    assert outcome.handoff_occurred is True
    assert outcome.probe.get_status == 200
    assert outcome.invariants.all_passed is False
    assert outcome.invariants.silent_failure_detected is True
    assert outcome.verdict.status == "silent_failure"
    assert outcome.verdict.receipt_hash_prefix == outcome.receipt.receipt_hash[:12]
    assert outcome.grounding_audit.passed is True


def test_e2e_stale_duplicate_content_length_survives_bug_1025(tmp_path: Path) -> None:
    ledger_path = tmp_path / "e2e_stale.jsonl"
    with LocalFixtureServer() as srv:
        outcome = run_scheduled_monitor(
            target=srv.target_for("stale-duplicate-cl"),
            provider_mode="mock",
            scenario="stale-duplicate-cl",
            ledger_path=ledger_path,
        )
    assert outcome.scheduler_run_state == "finished"
    assert outcome.probe.head_ok is False
    assert outcome.probe.head_error is not None
    assert "invalid literal for int()" in outcome.probe.head_error
    assert outcome.probe.get_status == 200
    assert outcome.invariants.silent_failure_detected is True
    assert "freshness_sla" in outcome.invariants.failed_invariants
    assert outcome.verdict.status == "silent_failure"
    assert outcome.grounding_audit.passed is True


def test_e2e_transient_429_retries_via_cron_error_and_recovers(tmp_path: Path) -> None:
    ledger_path = tmp_path / "e2e_retry.jsonl"
    with LocalFixtureServer() as srv:
        outcome = run_scheduled_monitor(
            target=srv.target_for("rate-limited"),
            provider_mode="mock",
            scenario="rate-limited",
            ledger_path=ledger_path,
            retry_transient_in_scheduler=True,
            max_attempts=3,
        )
    assert outcome.scheduler_run_state == "finished"
    assert outcome.scheduler_attempts >= 2
    assert outcome.handoff_occurred is True
    assert outcome.invariants.all_passed is True
    assert outcome.verdict.status == "healthy"
    assert outcome.grounding_audit.passed is True

    ok, count, errors = ReceiptLedger(ledger_path).verify()
    assert ok is True
    assert count == 1
    assert errors == []
