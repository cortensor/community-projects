"""End-to-end integration tests running the real OpenMinion 0.1.24 runtime stack via local HTTP."""

from __future__ import annotations

import json
from pathlib import Path

from solaudit_minion.pipeline import AuditRunConfig, run_solaudit

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
V1_SOL = SAMPLES_DIR / "CortensorStakingVault_v1.sol"
V2_SOL = SAMPLES_DIR / "CortensorStakingVault_v2_fixed.sol"


def test_full_openminion_v1_to_v2_e2e_workflow(tmp_path: Path) -> None:
    """Exercise APIRuntime, Agent, @tool, subagent(), PolicyCtl approval_callback, MemoryBundle, and submit_turn()."""
    state_dir = tmp_path / "state"
    out_v1 = tmp_path / "out_v1"
    out_v2 = tmp_path / "out_v2"

    # Run 1: Vulnerable CortensorStakingVault v1
    r1 = run_solaudit(
        AuditRunConfig(
            contract_path=V1_SOL,
            output_dir=out_v1,
            state_dir=state_dir,
            provider="offline",
            timeout_seconds=60,
        )
    )
    assert r1.openminion_version == "0.1.24"
    assert r1.verdict.contract_name == "CortensorStakingVault"
    assert r1.verdict.risk_rating == "BLOCK_DEPLOY"
    assert r1.grounding.passed is True
    assert r1.grounding.verified_findings >= 5
    assert r1.publisher_deny_verified is True
    assert r1.publisher_allow_verified is True
    assert r1.publisher_replay_blocked is True
    assert r1.destructive_patch_blocked is True
    assert r1.stream_chunk_count > 0
    assert r1.report_path and Path(r1.report_path).is_file()
    assert r1.invariant_test_path and Path(r1.invariant_test_path).is_file()
    assert r1.memory_bundle_path and Path(r1.memory_bundle_path).is_file()
    # Original Solidity file must never be mutated by the denied destructive tool
    assert "VULN-01" in V1_SOL.read_text(encoding="utf-8")

    # Run 2: Patched CortensorStakingVault v2 sharing the same state_dir & session
    r2 = run_solaudit(
        AuditRunConfig(
            contract_path=V2_SOL,
            output_dir=out_v2,
            state_dir=state_dir,
            provider="offline",
            timeout_seconds=60,
            previous_contract_path=V1_SOL,
        )
    )
    assert r2.session_id == r1.session_id
    assert r2.verdict.risk_rating == "REVIEW_REQUIRED"
    assert r2.remediation_delta.previous_run_sha256 == r1.contract_sha256
    assert r2.remediation_delta.fixed_rules == [
        "SOL-AC-01",
        "SOL-REENT-01",
        "SOL-RET-01",
        "SOL-TXORIGIN-01",
    ]
    assert r2.remediation_delta.persisting_rules == ["SOL-PREC-01"]
    assert r2.remediation_delta.new_rules == []
    assert r2.publisher_allow_verified is True

    # Verify JSON receipt was persisted cleanly
    receipt_json = out_v2 / "cortensorstakingvault_v2_fixed_receipt.json"
    assert receipt_json.is_file()
    loaded = json.loads(receipt_json.read_text(encoding="utf-8"))
    assert loaded["verdict"]["risk_rating"] == "REVIEW_REQUIRED"
