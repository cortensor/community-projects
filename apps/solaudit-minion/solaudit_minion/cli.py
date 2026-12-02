"""Command-line interface for SolAuditMinion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analyzer import diff_solidity_files
from .models import RunReceipt
from .pipeline import AuditRunConfig, run_solaudit


def _print_receipt_summary(receipt: RunReceipt) -> None:
    print(f"\n=== SolAuditMinion ({receipt.mode} | {receipt.provider} / {receipt.model}) ===")
    print(f"OpenMinion SDK : {receipt.openminion_version}")
    print(f"Contract       : {Path(receipt.contract_path).name} (sha256:{receipt.contract_sha256[:12]})")
    print(f"Risk Rating    : {receipt.verdict.risk_rating}")
    print(f"Findings       : {len(receipt.verdict.findings)} (grounding_pass={receipt.grounding.passed}, verified={receipt.grounding.verified_findings})")
    print(f"Delta          : {receipt.remediation_delta.summary}")
    print(
        "Policy Matrix  : "
        f"deny={receipt.publisher_deny_verified} "
        f"allow_once={receipt.publisher_allow_verified} "
        f"replay_blocked={receipt.publisher_replay_blocked} "
        f"destructive_blocked={receipt.destructive_patch_blocked}"
    )
    print(f"Stream Chunks  : {receipt.stream_chunk_count} ({', '.join(receipt.stream_chunk_kinds[:8])})")
    print(f"Report         : {receipt.report_path}")
    print(f"Invariant Test : {receipt.invariant_test_path}")
    print(f"MemoryBundle   : {receipt.memory_bundle_path}")
    print(f"Elapsed        : {receipt.elapsed_ms} ms")
    if receipt.errors:
        print(f"Notes/Errors   : {receipt.errors}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="solaudit-minion",
        description="Smart Contract Security Pre-Triage & Invariant Verification Agent on OpenMinion 0.1.24",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Run full OpenMinion pre-triage audit on one Solidity file")
    audit_p.add_argument("contract", help="Path to Solidity (.sol) file")
    audit_p.add_argument("--provider", choices=("offline", "openrouter", "cortensor", "ollama", "openai"), default="offline")
    audit_p.add_argument("--model", default=None, help="Override model id")
    audit_p.add_argument("--base-url", default=None, help="Override provider base URL")
    audit_p.add_argument("--output-dir", default="runs/output", help="Directory for audit report, invariant test, and receipt")
    audit_p.add_argument("--state-dir", default="runs/state", help="Isolated OpenMinion SQLite + MemoryBundle state directory")
    audit_p.add_argument("--session-id", default=None, help="Explicit OpenMinion session_id")
    audit_p.add_argument("--timeout", type=int, default=120, help="Turn timeout in seconds")
    audit_p.add_argument("--skip-policy-matrix", action="store_true", help="Skip DENY/replay/destructive probes")
    audit_p.add_argument("--skip-stream", action="store_true", help="Skip APIRuntime.submit_turn() streaming check")

    diff_p = sub.add_parser("diff", help="Deterministic static security diff between two Solidity revisions")
    diff_p.add_argument("old_contract", help="Baseline Solidity file")
    diff_p.add_argument("new_contract", help="Updated Solidity file")

    demo_p = sub.add_parser("demo", help="Run the 2-revision v1 -> v2 cross-run Remediation Delta demo")
    demo_p.add_argument("--provider", choices=("offline", "openrouter", "cortensor", "ollama", "openai"), default="offline")
    demo_p.add_argument("--model", default=None)
    demo_p.add_argument("--base-url", default=None)
    demo_p.add_argument("--output-dir", default="runs/demo_output")
    demo_p.add_argument("--state-dir", default="runs/demo_state")
    demo_p.add_argument("--timeout", type=int, default=120)

    args = parser.parse_args(argv)

    if args.command == "diff":
        result = diff_solidity_files(args.old_contract, args.new_contract)
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "audit":
        receipt = run_solaudit(
            AuditRunConfig(
                contract_path=Path(args.contract),
                output_dir=Path(args.output_dir),
                state_dir=Path(args.state_dir),
                provider=args.provider,
                model=args.model,
                base_url=args.base_url,
                session_id=args.session_id,
                timeout_seconds=args.timeout,
                verify_policy_matrix=not args.skip_policy_matrix,
                run_stream_stage=not args.skip_stream,
            )
        )
        _print_receipt_summary(receipt)
        return 0

    if args.command == "demo":
        root = Path(__file__).resolve().parent.parent
        v1 = root / "samples" / "CortensorStakingVault_v1.sol"
        v2 = root / "samples" / "CortensorStakingVault_v2_fixed.sol"
        out = Path(args.output_dir)
        state = Path(args.state_dir)
        r1 = run_solaudit(
            AuditRunConfig(
                contract_path=v1,
                output_dir=out / "run1_v1",
                state_dir=state,
                provider=args.provider,
                model=args.model,
                base_url=args.base_url,
                timeout_seconds=args.timeout,
            )
        )
        _print_receipt_summary(r1)
        r2 = run_solaudit(
            AuditRunConfig(
                contract_path=v2,
                output_dir=out / "run2_v2_delta",
                state_dir=state,
                provider=args.provider,
                model=args.model,
                base_url=args.base_url,
                timeout_seconds=args.timeout,
                previous_contract_path=v1,
            )
        )
        _print_receipt_summary(r2)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
