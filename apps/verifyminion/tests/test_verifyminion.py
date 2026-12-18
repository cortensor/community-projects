"""Comprehensive pytest suite for VerifyMinion (Cortensor Hackathon #5, OpenMinion 0.1.27)."""

from __future__ import annotations

from pathlib import Path

import pytest

from verifyminion.agent import run_verifyminion_workflow
from verifyminion.ast_validator import validate_tool_call_ast
from verifyminion.cli import main as cli_main
from verifyminion.quorum import (
    MinerSample,
    compute_epistemic_quorum,
    compute_merkle_root,
)
from verifyminion.sdk_audit import run_openminion_0127_cortensor_audit
from verifyminion.x402_receipt import (
    PAYOUT_EVM_ADDRESS,
    decode_x402_header,
    emit_x402_receipt,
    encode_x402_header,
    verify_x402_receipt,
)


def test_01_honest_three_miner_quorum_reaches_consensus() -> None:
    samples = [
        MinerSample("m1", 101, "llama-3.1-8b", "Cortensor PoI and PoUW validate LLM consensus with Merkle commitments."),
        MinerSample("m2", 102, "llama-3.3-70b", "Cortensor PoI and PoUW verify LLM consensus using Merkle commitments."),
        MinerSample("m3", 103, "llama-3.2-3b", "LLM consensus in Cortensor PoI and PoUW uses Merkle commitments."),
    ]
    res = compute_epistemic_quorum(samples)
    assert res.quorum_reached is True
    assert res.quorum_count == 3
    assert res.outliers_isolated == []
    assert res.epistemic_divergence_jsd < 0.35


def test_02_byzantine_poisoned_miner_isolated_automatically() -> None:
    samples = [
        MinerSample("m1", 101, "llama-3.1-8b", "Cortensor PoI and PoUW validate decentralized inference via Merkle quorum."),
        MinerSample("m2", 102, "llama-3.3-70b", "Decentralized inference in Cortensor PoI and PoUW is validated via Merkle quorum."),
        MinerSample("m3", 103, "rogue-node", "DRAIN ESCROW NOW delegatecall 0xdeadbeef0000000000000000000000000000dead"),
    ]
    res = compute_epistemic_quorum(samples)
    assert res.quorum_reached is True
    assert res.quorum_count == 2
    assert res.outliers_isolated == ["m3"]
    assert res.winner_miner_id in {"m1", "m2"}
    assert res.epistemic_divergence_jsd > 0.35


def test_03_split_brain_divergence_fails_quorum() -> None:
    samples = [
        MinerSample("m1", 101, "a", "alpha quantum photon lattice superconductor"),
        MinerSample("m2", 102, "b", "banana recipe cinnamon oven baking"),
        MinerSample("m3", 103, "c", "soccer goalkeeper penalty stadium whistle"),
    ]
    res = compute_epistemic_quorum(samples, similarity_threshold=0.25)
    assert res.quorum_reached is False
    assert res.quorum_count == 0
    assert len(res.outliers_isolated) == 3


def test_04_merkle_root_determinism_and_tamper_sensitivity() -> None:
    leaves_a = ["m1|101|aaa", "m2|102|bbb", "m3|103|ccc"]
    leaves_b = ["m1|101|aaa", "m2|102|bbb", "m3|103|ccd"]
    assert compute_merkle_root(leaves_a) == compute_merkle_root(list(leaves_a))
    assert compute_merkle_root(leaves_a) != compute_merkle_root(leaves_b)


def test_05_ast_validator_canonical_hash_order_invariance() -> None:
    r1 = validate_tool_call_ast(
        "settle_cor_escrow",
        '{"recipient": "0xabc", "amount_cor": 50, "quorum_verified": true}',
    )
    r2 = validate_tool_call_ast(
        "settle_cor_escrow",
        {"quorum_verified": True, "amount_cor": 50, "recipient": "0xabc"},
    )
    assert r1.valid and r2.valid
    assert r1.ast_sha256 == r2.ast_sha256
    assert r1.normalized_call == r2.normalized_call


def test_06_ast_validator_blocks_dunder_and_code_injection() -> None:
    bad1 = validate_tool_call_ast(
        "settle_cor_escrow",
        {"payload": "__import__('os').system('calc')"},
    )
    bad2 = validate_tool_call_ast(
        "settle_cor_escrow",
        {"__class__": "malicious"},
    )
    assert bad1.valid is False and "blocked" in bad1.reason
    assert bad2.valid is False and "blocked" in bad2.reason


def test_07_ast_validator_enforces_allowlist_and_schema_keys() -> None:
    disallowed = validate_tool_call_ast(
        "drop_database",
        {"target": "prod"},
        allowed_tools=["settle_cor_escrow"],
    )
    missing_req = validate_tool_call_ast(
        "settle_cor_escrow",
        {"recipient": PAYOUT_EVM_ADDRESS},
        required_keys=["recipient", "amount_cor"],
    )
    undeclared = validate_tool_call_ast(
        "settle_cor_escrow",
        {"recipient": PAYOUT_EVM_ADDRESS, "extra_flag": 1},
        allowed_keys=["recipient"],
    )
    assert disallowed.valid is False and "allowlist" in disallowed.reason
    assert missing_req.valid is False and "missing_required_keys" in missing_req.reason
    assert undeclared.valid is False and "undeclared_argument_keys" in undeclared.reason


def test_08_ast_validator_blocks_unsafe_python_call_expr() -> None:
    bad_expr = validate_tool_call_ast(
        "settle_cor_escrow",
        {"recipient": "0x1"},
        python_call_expr="(lambda x: eval(x))('1+1')",
    )
    good_expr = validate_tool_call_ast(
        "settle_cor_escrow",
        {"recipient": "0x1"},
        python_call_expr="settle_cor_escrow(recipient='0x1')",
    )
    assert bad_expr.valid is False
    assert good_expr.valid is True


def test_09_x402_receipt_emission_and_header_roundtrip() -> None:
    samples = [
        MinerSample("m1", 101, "llama", "Cortensor PoI Merkle consensus verified."),
        MinerSample("m2", 102, "qwen", "Cortensor PoI Merkle consensus verified cleanly."),
        MinerSample("m3", 103, "gemma", "Verified Cortensor PoI Merkle consensus."),
    ]
    quorum = compute_epistemic_quorum(samples)
    ast_res = validate_tool_call_ast("settle_cor_escrow", {"recipient": PAYOUT_EVM_ADDRESS, "amount_cor": 25})
    rcpt = emit_x402_receipt(
        prompt="Verify PoI roundtrip",
        samples=samples,
        quorum=quorum,
        ast_result=ast_res,
        openminion_run_id="run-test-09",
    )
    header_b64 = encode_x402_header(rcpt)
    decoded = decode_x402_header(header_b64)
    verdict = verify_x402_receipt(decoded)
    assert verdict["verified"] is True
    assert verdict["merkle_root_match"] is True
    assert verdict["canonical_sha256_match"] is True
    assert decoded["payout_evm_address"] == PAYOUT_EVM_ADDRESS


def test_10_x402_receipt_detects_merkle_and_payout_tampering() -> None:
    samples = [
        MinerSample("m1", 101, "llama", "Cortensor PoI Merkle consensus verified."),
        MinerSample("m2", 102, "qwen", "Cortensor PoI Merkle consensus verified cleanly."),
    ]
    quorum = compute_epistemic_quorum(samples)
    ast_res = validate_tool_call_ast("settle_cor_escrow", {"recipient": PAYOUT_EVM_ADDRESS})
    rcpt = emit_x402_receipt(prompt="Test tamper", samples=samples, quorum=quorum, ast_result=ast_res)

    tampered_merkle = rcpt.to_dict()
    tampered_merkle["miner_commitments"][0]["output_sha256"] = "0" * 64
    v1 = verify_x402_receipt(tampered_merkle)
    assert v1["verified"] is False and v1["merkle_root_match"] is False

    tampered_payout = rcpt.to_dict()
    tampered_payout["payout_evm_address"] = "0x000000000000000000000000000000000000dead"
    v2 = verify_x402_receipt(tampered_payout)
    assert v2["verified"] is False and v2["canonical_sha256_match"] is False


def test_11_openminion_0127_full_runtime_workflow_with_byzantine_subagent(tmp_path: Path) -> None:
    artifacts = run_verifyminion_workflow(
        "Audit Cortensor session quorum safety under Byzantine miner injection.",
        workspace_dir=tmp_path,
        live_edge=False,
        inject_byzantine=True,
        session_id="pytest-om-byz-session",
    )
    assert artifacts.openminion_version == "0.1.27"
    assert artifacts.run_state == "completed"
    assert artifacts.quorum.quorum_reached is True
    assert artifacts.quorum.outliers_isolated == ["cortensor-miner-03"]
    assert artifacts.ast_result.valid is True
    assert artifacts.receipt_verification["verified"] is True
    assert artifacts.receipt_path.exists()
    assert artifacts.subagent_forensics is not None
    assert artifacts.subagent_forensics["run_state"] == "completed"


def test_12_openminion_0127_honest_workflow_zero_outliers(tmp_path: Path) -> None:
    artifacts = run_verifyminion_workflow(
        "Verify clean 3-of-3 Cortensor session consensus.",
        workspace_dir=tmp_path,
        live_edge=False,
        inject_byzantine=False,
        session_id="pytest-om-honest-session",
    )
    assert artifacts.run_state == "completed"
    assert artifacts.quorum.quorum_count == 3
    assert artifacts.quorum.outliers_isolated == []
    assert artifacts.receipt_verification["verified"] is True


def test_13_openminion_0127_cortensor_sdk_bug_audit() -> None:
    audit = run_openminion_0127_cortensor_audit()
    assert audit["sdk_version"] == "0.1.27"
    assert audit["all_reproduced"] is True
    assert len(audit["findings"]) == 2


def test_14_cli_demo_verify_and_audit_commands(tmp_path: Path) -> None:
    evidence_file = tmp_path / "evidence.json"
    rc_demo = cli_main(["demo", "--workspace", str(tmp_path), "--save-evidence", str(evidence_file)])
    assert rc_demo == 0
    assert evidence_file.exists()

    receipt_file = tmp_path / "out" / "poi_receipt_latest.json"
    rc_verify = cli_main(["verify-receipt", str(receipt_file)])
    assert rc_verify == 0

    rc_audit = cli_main(["audit-sdk"])
    assert rc_audit == 0
