"""End-to-end tests exercising real OpenMinion 0.1.26 APIRuntime, Agent, Tools, Handoff, Policy, Sessions & Memory."""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path

import pytest
from openminion import MemoryBundle

from cortensor_poi_guard.agent import PoiGuardService
from cortensor_poi_guard.config import PoiGuardConfig


@pytest.fixture(scope="module")
def poi_service():
    logging.disable(logging.WARNING)
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    cfg = PoiGuardConfig(mode="demo", data_dir=Path(tmp.name))
    svc = PoiGuardService(cfg)
    svc.start()
    try:
        yield svc
    finally:
        svc.close()
        tmp.cleanup()


def test_healthy_quorum_approves_and_promotes_release(poi_service: PoiGuardService) -> None:
    record = poi_service.run_verification(
        scenario="healthy_quorum", approve_promotion=True
    )
    assert record.verdict.decision == "APPROVE_RELEASE"
    assert record.verdict.quorum_passed is True
    assert record.verdict.release_promoted is True
    assert record.verdict.consensus_score >= 0.80
    assert record.openminion_run_state == "completed"
    assert record.memory_record_id is not None

    executed_tools = [t["tool_name"] for t in record.tool_trace]
    assert "probe_cortensor_sessions" in executed_tools
    assert "score_consensus_quorum" in executed_tools
    assert "record_verification_memory" in executed_tools
    assert "promote_release_gate" in executed_tools

    promo_approvals = [
        ev for ev in record.approval_events if ev.tool_name == "promote_release_gate"
    ]
    assert len(promo_approvals) == 1
    assert promo_approvals[0].approved is True


def test_operator_denial_blocks_dangerous_promotion_via_action_policy(
    poi_service: PoiGuardService,
) -> None:
    record = poi_service.run_verification(
        scenario="healthy_quorum", approve_promotion=False
    )
    assert record.verdict.decision == "HOLD_FOR_REVIEW"
    assert record.verdict.quorum_passed is True
    assert record.verdict.release_promoted is False
    assert record.openminion_run_state == "confirmation_denied"
    promo_approvals = [
        ev for ev in record.approval_events if ev.tool_name == "promote_release_gate"
    ]
    assert len(promo_approvals) == 1
    assert promo_approvals[0].approved is False


def test_byzantine_drift_executes_forensic_subagent_handoff_and_blocks(
    poi_service: PoiGuardService,
) -> None:
    record = poi_service.run_verification(
        scenario="byzantine_drift", approve_promotion=True
    )
    assert record.verdict.decision == "BLOCK_RELEASE"
    assert record.verdict.quorum_passed is False
    assert record.verdict.release_promoted is False
    assert record.verdict.forensic_handoff_executed is True
    assert record.consensus is not None
    assert record.consensus.outlier_miners == ["miner-cortensor-rogue-103"]
    assert record.forensic_finding is not None
    assert record.forensic_finding.severity == "critical"
    assert "miner-cortensor-rogue-103" in record.forensic_finding.suspected_miners


def test_urn_retry_recovery_and_session_failover_scenarios(
    poi_service: PoiGuardService,
) -> None:
    urn_rec = poi_service.run_verification(
        scenario="urn_retry_recovery", approve_promotion=True
    )
    assert urn_rec.verdict.decision == "APPROVE_RELEASE"
    assert urn_rec.consensus is not None
    assert urn_rec.consensus.telemetry.urn_recoveries == 1
    assert urn_rec.forensic_finding is not None

    fo_rec = poi_service.run_verification(
        scenario="session_failover", approve_promotion=True
    )
    assert fo_rec.verdict.decision == "APPROVE_RELEASE"
    assert fo_rec.consensus is not None
    assert fo_rec.consensus.telemetry.failover_events == 1


def test_latency_degradation_triggers_sla_hold(poi_service: PoiGuardService) -> None:
    record = poi_service.run_verification(
        scenario="latency_degradation", approve_promotion=True
    )
    assert record.verdict.decision == "HOLD_FOR_REVIEW"
    assert record.verdict.release_promoted is False
    assert record.consensus is not None
    assert record.consensus.telemetry.latency_p95_ms > 900.0
    assert record.forensic_finding is not None
    assert record.forensic_finding.severity == "medium"


def test_session_resume_memory_bundle_and_diagnostics(
    poi_service: PoiGuardService,
) -> None:
    runs = poi_service.list_runs()
    assert len(runs) >= 5
    session_id = runs[0].openminion_session_id
    assert session_id

    followup = poi_service.run_followup_turn(
        session_id=session_id,
        question="Follow-up: explain previous release audit verdict.",
    )
    assert followup["session_id"] == session_id
    assert followup["run_state"] == "completed"
    assert followup["verdict"]["memory_recorded"] is True

    bundle_dict = poi_service.export_memory_bundle()
    assert bundle_dict["version"] == "memory_bundle.v1"
    assert len(bundle_dict["items"]) >= 5
    # Verify round-trip through real OpenMinion MemoryBundle.from_json
    restored = MemoryBundle.from_json(json.dumps(bundle_dict))
    assert restored.version == "memory_bundle.v1"

    diag = poi_service.get_diagnostics()
    assert diag["openminion_version"].startswith("0.1.")
    assert diag["brain_bridge_active"] is True
    assert diag["registered_builtin_tools_count"] >= 50
    assert diag["persisted_sessions_count"] >= 1
