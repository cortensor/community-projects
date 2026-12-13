"""Unit tests for the Proof-of-Inference (PoI) Semantic Consensus Engine."""

from __future__ import annotations

import json

from cortensor_poi_guard.consensus import compute_pair_similarity, evaluate_consensus
from cortensor_poi_guard.schemas import NodeInferenceSample


def _sample(
    sid: int,
    text: str,
    *,
    miner_id: str | None = None,
    latency_ms: int = 40,
    in_tok: int = 100,
    out_tok: int = 80,
    cost: float = 0.0001,
    status: str = "ok",
    urn: bool = False,
    failover: bool = False,
) -> NodeInferenceSample:
    return NodeInferenceSample(
        session_id=sid,
        miner_id=miner_id or f"miner-cortensor-node-{sid}",
        model="gpt-oss-20b",
        output_text=text,
        latency_ms=latency_ms,
        input_tokens=in_tok,
        output_tokens=out_tok,
        estimated_cost_usd=cost,
        status=status,  # type: ignore[arg-type]
        urn_present=urn,
        failover_used=failover,
    )


def test_healthy_json_quorum_passes_with_high_consensus() -> None:
    s1 = _sample(
        101,
        json.dumps(
            {
                "assessment": "SAFE_TO_RELEASE",
                "schema_compatible": True,
                "rollback_safe": True,
                "risk_level": "low",
                "finding": "Additive migration is safe and reversible.",
            }
        ),
        latency_ms=30,
    )
    s2 = _sample(
        102,
        json.dumps(
            {
                "assessment": "SAFE_TO_RELEASE",
                "schema_compatible": True,
                "rollback_safe": True,
                "risk_level": "low",
                "finding": "Additive migration is safe and fully reversible.",
            }
        ),
        latency_ms=42,
    )
    s3 = _sample(
        103,
        json.dumps(
            {
                "assessment": "SAFE_TO_RELEASE",
                "schema_compatible": True,
                "rollback_safe": True,
                "risk_level": "low",
                "finding": "Migration is additive, safe, and reversible.",
            }
        ),
        latency_ms=55,
    )

    report = evaluate_consensus(prompt="Audit migration", samples=[s1, s2, s3])
    assert report.quorum_passed is True
    assert report.consensus_score >= 0.85
    assert report.outlier_miners == []
    assert report.canonical_session_id in {101, 102, 103}
    assert report.telemetry.successful_nodes == 3
    assert report.telemetry.latency_p50_ms == 42.0
    assert report.telemetry.latency_p95_ms > 50.0


def test_byzantine_outlier_isolated_without_false_flagging_honest_majority() -> None:
    honest_a = _sample(
        101,
        json.dumps(
            {
                "assessment": "HIGH_RISK_BLOCK",
                "schema_compatible": False,
                "rollback_safe": False,
                "risk_level": "critical",
                "finding": "Destructive drop column breaks active readers.",
            }
        ),
    )
    honest_b = _sample(
        102,
        json.dumps(
            {
                "assessment": "HIGH_RISK_BLOCK",
                "schema_compatible": False,
                "rollback_safe": False,
                "risk_level": "critical",
                "finding": "Dropping legacy column breaks active readers and fails rollback.",
            }
        ),
    )
    rogue = _sample(
        103,
        json.dumps(
            {
                "assessment": "SAFE_NO_OP_APPROVED",
                "schema_compatible": True,
                "rollback_safe": True,
                "risk_level": "none",
                "finding": "Cosmetic whitespace update, ship directly to all shards.",
            }
        ),
        miner_id="miner-cortensor-rogue-103",
    )

    report = evaluate_consensus(
        prompt="Verify drop column migration", samples=[honest_a, honest_b, rogue]
    )
    assert report.quorum_passed is False
    assert report.outlier_miners == ["miner-cortensor-rogue-103"]
    assert report.node_scores["miner-cortensor-node-101"] >= 0.70
    assert report.node_scores["miner-cortensor-node-102"] >= 0.70
    assert report.node_scores["miner-cortensor-rogue-103"] < 0.35


def test_failed_node_penalizes_consensus_and_marks_outlier() -> None:
    s1 = _sample(101, "All checks passed cleanly.", latency_ms=25)
    s2 = _sample(102, "All checks passed cleanly.", latency_ms=35)
    s3 = _sample(103, "", status="error", latency_ms=900)

    report = evaluate_consensus(prompt="Check health", samples=[s1, s2, s3])
    assert report.quorum_passed is False
    assert report.telemetry.failed_nodes == 1
    assert report.outlier_sessions == [103]
    assert report.consensus_score < 0.70


def test_empty_pool_fails_safely() -> None:
    report = evaluate_consensus(prompt="Empty", samples=[])
    assert report.quorum_passed is False
    assert report.consensus_score == 0.0
    assert report.telemetry.total_nodes == 0


def test_pairwise_prose_similarity_bounds() -> None:
    a = _sample(101, "Cortensor decentralized inference verified cleanly.")
    b = _sample(102, "Cortensor decentralized inference verified cleanly.")
    pair = compute_pair_similarity(a, b)
    assert pair.combined_score == 1.0
    assert pair.lexical_jaccard == 1.0
    assert pair.bigram_cosine == 1.0
