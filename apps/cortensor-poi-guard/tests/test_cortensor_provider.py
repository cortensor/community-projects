"""Integration tests driving real OpenMinion 0.1.26 CortensorProvider over HTTP."""

from __future__ import annotations

from cortensor_poi_guard.consensus import evaluate_consensus
from cortensor_poi_guard.cortensor_client import probe_cortensor_session_pool
from cortensor_poi_guard.mock_router import LocalCortensorRouterSimulator


def test_cortensor_provider_healthy_completion_pool() -> None:
    with LocalCortensorRouterSimulator() as sim:
        sim.set_scenario("healthy_quorum")
        samples = probe_cortensor_session_pool(
            prompt="Audit release v2.4.0 checkout-api migration.",
            session_ids=[101, 102, 103],
            base_url=sim.completions_url,
        )
        assert len(samples) == 3
        assert all(s.status == "ok" for s in samples)
        assert all(s.api_mode == "cortensor_completion" for s in samples)

        report = evaluate_consensus(prompt="Audit release v2.4.0", samples=samples)
        assert report.quorum_passed is True
        assert report.consensus_score >= 0.80
        assert report.outlier_miners == []


def test_cortensor_provider_offchain_urn_retry_recovery() -> None:
    with LocalCortensorRouterSimulator() as sim:
        sim.set_scenario("urn_retry_recovery")
        samples = probe_cortensor_session_pool(
            prompt="Verify router v2 off-chain encryption readiness.",
            session_ids=[101, 102, 103],
            base_url=sim.completions_url,
            result_wait_attempts=4,
            result_wait_interval_seconds=0.02,
        )
        assert len(samples) == 3
        assert all(s.status == "ok" for s in samples)
        session_102 = next(s for s in samples if s.session_id == 102)
        assert session_102.urn_present is True
        assert session_102.attempts >= 2


def test_cortensor_provider_session_pool_failover() -> None:
    with LocalCortensorRouterSimulator() as sim:
        sim.set_scenario("session_failover")
        samples = probe_cortensor_session_pool(
            prompt="Validate gateway rate-limiter config update.",
            session_ids=[101, 102, 103],
            backup_session_id=104,
            base_url=sim.completions_url,
        )
        assert len(samples) == 3
        assert all(s.status == "ok" for s in samples)
        failover_samples = [s for s in samples if s.failover_used]
        assert len(failover_samples) == 1
        assert failover_samples[0].session_id == 104
        assert failover_samples[0].telemetry["requested_session_id"] == 101


def test_cortensor_provider_byzantine_drift_isolation() -> None:
    with LocalCortensorRouterSimulator() as sim:
        sim.set_scenario("byzantine_drift")
        samples = probe_cortensor_session_pool(
            prompt="Verify drop column migration 0042.",
            session_ids=[101, 102, 103],
            base_url=sim.completions_url,
        )
        report = evaluate_consensus(prompt="Verify drop column migration", samples=samples)
        assert report.quorum_passed is False
        assert report.outlier_miners == ["miner-cortensor-rogue-103"]
