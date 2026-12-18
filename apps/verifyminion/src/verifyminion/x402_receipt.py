"""RFC-8785 Canonical x402 Proof-of-Inference Receipt Emitter & Cryptographic Replay Verifier."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import json
from typing import Any, Mapping, Sequence

from .ast_validator import ASTValidationResult, canonical_json
from .quorum import MinerSample, QuorumResult, compute_merkle_root, sha256_hex

PAYOUT_EVM_ADDRESS = "0x2e7c1b78f1e0847032680e92e794c33480db7d73"


@dataclass(frozen=True)
class X402PoIReceipt:
    protocol: str
    sdk: str
    task_sha256: str
    miner_merkle_root: str
    miner_commitments: list[dict[str, Any]]
    quorum_reached: bool
    quorum_count: int
    total_miners: int
    outliers_isolated: list[str]
    epistemic_divergence_jsd: float
    winner_miner_id: str
    winner_output_sha256: str
    ast_valid: bool
    ast_sha256: str | None
    openminion_run_id: str
    openminion_session_id: str
    payout_evm_address: str
    receipt_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def emit_x402_receipt(
    *,
    prompt: str,
    samples: Sequence[MinerSample],
    quorum: QuorumResult,
    ast_result: ASTValidationResult,
    openminion_run_id: str = "local-run",
    openminion_session_id: str = "cortensor-session-01",
    payout_evm_address: str = PAYOUT_EVM_ADDRESS,
) -> X402PoIReceipt:
    commitments = [
        {
            "miner_id": s.miner_id,
            "session_id": s.session_id,
            "model": s.model,
            "output_sha256": s.output_sha256,
            "live_inference": s.live_inference,
        }
        for s in samples
    ]
    core: dict[str, Any] = {
        "protocol": "cortensor-poi-pouw-x402-v1",
        "sdk": "openminion==0.1.27",
        "task_sha256": sha256_hex(prompt),
        "miner_merkle_root": quorum.miner_merkle_root,
        "miner_commitments": commitments,
        "quorum_reached": quorum.quorum_reached,
        "quorum_count": quorum.quorum_count,
        "total_miners": quorum.total_miners,
        "outliers_isolated": list(quorum.outliers_isolated),
        "epistemic_divergence_jsd": quorum.epistemic_divergence_jsd,
        "winner_miner_id": quorum.winner_miner_id,
        "winner_output_sha256": quorum.winner_output_sha256,
        "ast_valid": ast_result.valid,
        "ast_sha256": ast_result.ast_sha256,
        "openminion_run_id": openminion_run_id,
        "openminion_session_id": openminion_session_id,
        "payout_evm_address": payout_evm_address,
    }
    digest = sha256_hex(canonical_json(core))
    return X402PoIReceipt(**core, receipt_sha256=digest)


def encode_x402_header(receipt: X402PoIReceipt | Mapping[str, Any]) -> str:
    payload = receipt.to_dict() if isinstance(receipt, X402PoIReceipt) else dict(receipt)
    raw = canonical_json(payload).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_x402_header(header_value: str) -> dict[str, Any]:
    padded = header_value + "=" * (-len(header_value) % 4)
    raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    return json.loads(raw)


def verify_x402_receipt(receipt: X402PoIReceipt | Mapping[str, Any]) -> dict[str, Any]:
    """Deterministically replay-verify Merkle root, canonical SHA-256 digest, quorum & AST gates."""
    data = receipt.to_dict() if isinstance(receipt, X402PoIReceipt) else dict(receipt)
    commitments = data.get("miner_commitments")
    if not isinstance(commitments, list) or not commitments:
        return {"verified": False, "reason": "missing_miner_commitments"}

    leaves = [
        f"{m.get('miner_id')}|{m.get('session_id')}|{m.get('output_sha256')}"
        for m in commitments
    ]
    expected_merkle = compute_merkle_root(leaves)
    claimed_digest = data.get("receipt_sha256")
    core = {k: v for k, v in data.items() if k != "receipt_sha256"}
    expected_digest = sha256_hex(canonical_json(core))

    merkle_ok = expected_merkle == data.get("miner_merkle_root")
    digest_ok = expected_digest == claimed_digest
    quorum_ok = bool(data.get("quorum_reached"))
    ast_ok = bool(data.get("ast_valid"))
    winner_in_commitments = any(
        m.get("miner_id") == data.get("winner_miner_id")
        and m.get("output_sha256") == data.get("winner_output_sha256")
        for m in commitments
    )

    verified = merkle_ok and digest_ok and quorum_ok and ast_ok and winner_in_commitments
    return {
        "verified": verified,
        "merkle_root_match": merkle_ok,
        "canonical_sha256_match": digest_ok,
        "quorum_reached": quorum_ok,
        "ast_valid": ast_ok,
        "winner_commitment_match": winner_in_commitments,
        "expected_merkle_root": expected_merkle,
        "expected_receipt_sha256": expected_digest,
    }
