"""Command-line interface for VerifyMinion (Cortensor Hackathon #5)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .agent import run_verifyminion_workflow
from .sdk_audit import run_openminion_0127_cortensor_audit
from .x402_receipt import verify_x402_receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verifyminion",
        description="VerifyMinion: Cortensor PoI/PoUW Semantic Quorum Router & x402 Verifier on OpenMinion 0.1.27",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Run end-to-end OpenMinion 0.1.27 PoI/PoUW verification workflow")
    p_demo.add_argument(
        "--prompt",
        default="Explain how Cortensor Proof-of-Inference (PoI) and Proof-of-Useful-Work (PoUW) detect Byzantine outlier miners during agent tool execution.",
    )
    p_demo.add_argument("--live", action="store_true", help="Use live 3-LLM Cloudflare Workers AI Cortensor edge pool")
    p_demo.add_argument("--no-byzantine", action="store_true", help="Disable Byzantine fault injection on Miner #3")
    p_demo.add_argument("--workspace", default=".", help="Workspace directory for OpenMinion runtime & x402 receipts")
    p_demo.add_argument("--save-evidence", default="", help="Optional JSON path to save full run evidence")

    p_ver = sub.add_parser("verify-receipt", help="Cryptographically replay-verify an x402 PoI receipt JSON file")
    p_ver.add_argument("receipt_file", help="Path to x402 PoI receipt JSON")

    sub.add_parser("audit-sdk", help="Run reproducible OpenMinion 0.1.27 CortensorProvider bug audit")

    args = parser.parse_args(argv)

    if args.command == "demo":
        artifacts = run_verifyminion_workflow(
            args.prompt,
            workspace_dir=Path(args.workspace),
            live_edge=bool(args.live),
            inject_byzantine=not bool(args.no_byzantine),
        )
        payload = {
            "openminion_version": artifacts.openminion_version,
            "provider_mode": artifacts.provider_mode,
            "run_id": artifacts.run_id,
            "run_state": artifacts.run_state,
            "session_id": artifacts.session_id,
            "stats": artifacts.stats,
            "runtime_posture": artifacts.runtime_posture,
            "approvals_recorded": artifacts.approvals_recorded,
            "subagent_forensics": artifacts.subagent_forensics,
            "quorum": {
                "quorum_reached": artifacts.quorum.quorum_reached,
                "quorum_count": artifacts.quorum.quorum_count,
                "total_miners": artifacts.quorum.total_miners,
                "winner_miner_id": artifacts.quorum.winner_miner_id,
                "epistemic_divergence_jsd": artifacts.quorum.epistemic_divergence_jsd,
                "miner_merkle_root": artifacts.quorum.miner_merkle_root,
                "outliers_isolated": artifacts.quorum.outliers_isolated,
                "per_miner_similarity": artifacts.quorum.per_miner_similarity,
            },
            "ast_validation": {
                "valid": artifacts.ast_result.valid,
                "reason": artifacts.ast_result.reason,
                "normalized_call": artifacts.ast_result.normalized_call,
                "ast_sha256": artifacts.ast_result.ast_sha256,
            },
            "x402_receipt": artifacts.x402_receipt.to_dict(),
            "x402_header_preview": artifacts.x402_header[:72] + "...",
            "receipt_verification": artifacts.receipt_verification,
            "agent_reply": artifacts.agent_reply,
        }
        if args.save_evidence:
            ev_path = Path(args.save_evidence)
            ev_path.parent.mkdir(parents=True, exist_ok=True)
            ev_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0 if artifacts.receipt_verification.get("verified") else 1

    if args.command == "verify-receipt":
        data = json.loads(Path(args.receipt_file).read_text(encoding="utf-8"))
        verdict = verify_x402_receipt(data)
        print(json.dumps(verdict, indent=2))
        return 0 if verdict.get("verified") else 1

    if args.command == "audit-sdk":
        report = run_openminion_0127_cortensor_audit()
        print(json.dumps(report, indent=2))
        return 0 if report.get("all_reproduced") else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
