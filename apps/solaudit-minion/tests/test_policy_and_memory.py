"""Unit tests for SolAuditApprovalGate and OpenMinion MemoryBundle delta tracking."""

from __future__ import annotations

from pathlib import Path

from solaudit_minion.analyzer import analyze_solidity_file, build_deterministic_verdict
from solaudit_minion.memory_store import (
    compute_remediation_delta,
    persist_audit_memory_bundle,
)
from solaudit_minion.policy import (
    DESTRUCTIVE_PATCH_TOOL,
    WRITE_ARTIFACTS_TOOL,
    SolAuditApprovalGate,
)

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
V1_SOL = SAMPLES_DIR / "CortensorStakingVault_v1.sol"
V2_SOL = SAMPLES_DIR / "CortensorStakingVault_v2_fixed.sol"


def test_approval_gate_enforces_single_use_and_fail_closed() -> None:
    gate = SolAuditApprovalGate(allow_artifact_write=True, allow_destructive=False)

    # First artifact write succeeds
    assert gate(WRITE_ARTIFACTS_TOOL, {"report_filename": "r.md"}, "appr-1") is True
    # Replay on the same gate is denied
    assert gate(WRITE_ARTIFACTS_TOOL, {"report_filename": "r.md"}, "appr-2") is False
    # Destructive tool is denied by default
    assert gate(DESTRUCTIVE_PATCH_TOOL, {"contract_path": "x.sol"}, "appr-3") is False
    # Unknown tool is denied fail-closed
    assert gate("exec.run", {"command": "rm -rf /"}, "appr-4") is False

    assert [r.decision for r in gate.records] == ["ALLOW_ONCE", "DENY", "DENY", "DENY"]
    assert "already_consumed" in gate.records[1].reason
    assert "destructive" in gate.records[2].reason
    assert "fail_closed" in gate.records[3].reason


def test_approval_gate_deny_mode_blocks_all_writes() -> None:
    gate = SolAuditApprovalGate(allow_artifact_write=False)
    assert gate(WRITE_ARTIFACTS_TOOL, {}, "appr-deny") is False
    assert gate.records[0].decision == "DENY"


def test_memory_bundle_persists_and_computes_v1_to_v2_remediation_delta(tmp_path: Path) -> None:
    bundle_path = tmp_path / "vault_bundle.json"
    v1_snap = analyze_solidity_file(V1_SOL)
    v1_verdict = build_deterministic_verdict(v1_snap)

    delta1 = compute_remediation_delta(bundle_path, v1_snap, v1_verdict)
    assert delta1.previous_run_sha256 is None
    assert len(delta1.new_rules) == 5

    receipt1 = persist_audit_memory_bundle(bundle_path, v1_snap, v1_verdict, session_id="s-1")
    assert receipt1["item_count"] == 1
    assert bundle_path.is_file()

    v2_snap = analyze_solidity_file(V2_SOL)
    v2_verdict = build_deterministic_verdict(v2_snap)
    delta2 = compute_remediation_delta(bundle_path, v2_snap, v2_verdict)
    assert delta2.previous_run_sha256 == v1_snap.sha256
    assert delta2.fixed_rules == ["SOL-AC-01", "SOL-REENT-01", "SOL-RET-01", "SOL-TXORIGIN-01"]
    assert delta2.persisting_rules == ["SOL-PREC-01"]
    assert delta2.new_rules == []

    receipt2 = persist_audit_memory_bundle(bundle_path, v2_snap, v2_verdict, session_id="s-1")
    assert receipt2["item_count"] == 2
