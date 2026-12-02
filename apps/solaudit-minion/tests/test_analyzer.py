"""Unit tests for deterministic Solidity static analyzer, diff engine, and grounding verifier."""

from __future__ import annotations

from pathlib import Path

from solaudit_minion.analyzer import (
    analyze_solidity_file,
    build_deterministic_verdict,
    diff_solidity_files,
    render_foundry_invariant_test,
    render_markdown_report,
    verify_verdict_grounding,
)
from solaudit_minion.models import AuditVerdict, SecurityFinding

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
V1_SOL = SAMPLES_DIR / "CortensorStakingVault_v1.sol"
V2_SOL = SAMPLES_DIR / "CortensorStakingVault_v2_fixed.sol"


def test_analyze_v1_detects_all_five_vulnerability_classes() -> None:
    snap = analyze_solidity_file(V1_SOL)
    assert snap.contract_name == "CortensorStakingVault"
    assert snap.pragma == "^0.8.20"
    assert "withdrawCollateral" in snap.functions
    assert "emergencyDrain" in snap.functions

    rule_ids = {s.rule_id for s in snap.signals}
    assert rule_ids == {
        "SOL-AC-01",
        "SOL-REENT-01",
        "SOL-TXORIGIN-01",
        "SOL-RET-01",
        "SOL-PREC-01",
    }
    ac_fns = {s.function_name for s in snap.signals if s.rule_id == "SOL-AC-01"}
    assert {"setRewardRate", "emergencyDrain"} <= ac_fns


def test_analyze_v2_fixes_four_classes_and_retains_precision_loss() -> None:
    snap = analyze_solidity_file(V2_SOL)
    rule_ids = {s.rule_id for s in snap.signals}
    assert rule_ids == {"SOL-PREC-01"}
    assert snap.signals[0].function_name == "previewReward"


def test_diff_solidity_files_reports_resolved_and_persisting_rules() -> None:
    diff = diff_solidity_files(V1_SOL, V2_SOL)
    assert diff["resolved_rules"] == [
        "SOL-AC-01",
        "SOL-REENT-01",
        "SOL-RET-01",
        "SOL-TXORIGIN-01",
    ]
    assert diff["persisting_rules"] == ["SOL-PREC-01"]
    assert diff["new_rules"] == []
    assert diff["added_lines"] > 0


def test_grounding_guard_rejects_hallucinated_lines_and_functions() -> None:
    snap = analyze_solidity_file(V1_SOL)
    hallucinated = AuditVerdict(
        contract_name="CortensorStakingVault",
        risk_rating="BLOCK_DEPLOY",
        executive_summary="Synthetic test",
        findings=[
            SecurityFinding(
                finding_id="BAD-01",
                rule_id="SOL-AC-01",
                title="Out of range line",
                severity="HIGH",
                function_name="emergencyDrain",
                line_number=9999,
                summary="bad line",
                exploit_scenario="bad",
                recommendation="fix",
                invariant_assertion="inv",
            ),
            SecurityFinding(
                finding_id="BAD-02",
                rule_id="SOL-REENT-01",
                title="Non-existent function",
                severity="HIGH",
                function_name="nonExistentMint",
                line_number=10,
                summary="bad fn",
                exploit_scenario="bad",
                recommendation="fix",
                invariant_assertion="inv",
            ),
        ],
        invariants=[],
    )
    check = verify_verdict_grounding(snap, hallucinated)
    assert check.passed is False
    assert check.verified_findings == 0
    assert len(check.rejected_findings) == 2


def test_markdown_and_foundry_invariant_renderers() -> None:
    snap = analyze_solidity_file(V1_SOL)
    verdict = build_deterministic_verdict(snap)
    grounding = verify_verdict_grounding(snap, verdict)
    assert grounding.passed is True
    md = render_markdown_report(snap, verdict, grounding, "Baseline")
    sol = render_foundry_invariant_test(verdict)
    assert "BLOCK_DEPLOY" in md
    assert "SOL-REENT-01" in md
    assert "contract CortensorStakingVaultInvariantSkeleton" in sol
    assert "function invariant_01_" in sol
