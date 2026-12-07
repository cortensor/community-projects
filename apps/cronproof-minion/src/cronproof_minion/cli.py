"""Command-line interface for CronProof Minion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .fixtures import SCENARIOS, LocalFixtureServer
from .models import CronProofRunOutcome, ProbeTarget
from .proofcron_engine import ReceiptLedger
from .tracevault_engine import audit_handoff_grounding, build_hallucinated_verdict
from .workflow import run_scheduled_monitor


def _print_outcome(outcome: CronProofRunOutcome, *, heading: str = "") -> None:
    if heading:
        print(f"\n=== {heading} ===")
    print(
        f"Run ID          : {outcome.run_id}  "
        f"(provider={outcome.provider_mode}, model={outcome.model}, elapsed={outcome.elapsed_ms}ms)"
    )
    print(
        f"CronScheduler   : state={outcome.scheduler_run_state}, "
        f"attempts={outcome.scheduler_attempts}, handoff={outcome.handoff_occurred}"
    )
    print(
        f"HTTP Probe      : GET={outcome.probe.get_status} "
        f"({outcome.probe.content_type or 'n/a'}, {outcome.probe.body_bytes}B) | "
        f"HEAD={outcome.probe.head_status if outcome.probe.head_ok else 'ERR'}"
    )
    if outcome.probe.head_error:
        print(f"HEAD Fault Note : {outcome.probe.head_error}")
    print(
        f"ProofCron       : all_passed={outcome.invariants.all_passed} | "
        f"silent_failure={outcome.invariants.silent_failure_detected} | "
        f"failed={outcome.invariants.failed_invariants}"
    )
    print(
        f"Signed Receipt  : {outcome.receipt.receipt_id} | "
        f"commit={outcome.receipt.pre_run_commitment_sha256[:12]} | "
        f"hash={outcome.receipt.receipt_hash[:16]}... | "
        f"hmac={outcome.receipt.signature_hmac_sha256[:16]}..."
    )
    print(
        f"IncidentVerdict : status={outcome.verdict.status} | "
        f"severity={outcome.verdict.severity} | "
        f"receipt_ref={outcome.verdict.receipt_hash_prefix}"
    )
    print(f"Root Cause      : {outcome.verdict.root_cause}")
    print(f"Handoff Summary : {outcome.verdict.handoff_summary}")
    print(
        f"TraceVault Audit: passed={outcome.grounding_audit.passed} "
        f"(facts={outcome.grounding_audit.facts_preserved}/{outcome.grounding_audit.total_facts_checked}, "
        f"forward_drops={outcome.grounding_audit.forward_drops}, "
        f"reverse_ungrounded={outcome.grounding_audit.reverse_ungrounded_claims})"
    )
    for finding in outcome.grounding_audit.findings:
        print(
            f"  - [{finding.direction.upper()}][{finding.severity}] "
            f"{finding.claim_or_fact}: {finding.reason}"
        )


def _cmd_run(args: argparse.Namespace) -> int:
    if args.target_url:
        target = ProbeTarget(
            name=args.target_name or "custom-endpoint",
            url=args.target_url,
            expected_status=args.expected_status,
            required_json_keys=args.require_key or ["status", "miners", "updated_at"],
            max_latency_ms=args.max_latency_ms,
            max_age_seconds=args.max_age_seconds,
            allow_private_hosts=args.allow_private_hosts,
        )
        outcome = run_scheduled_monitor(
            target=target,
            provider_mode=args.provider,
            scenario="custom",
            model=args.model,
            base_url=args.base_url,
            ledger_path=args.ledger_path,
        )
    else:
        with LocalFixtureServer() as server:
            target = server.target_for(args.scenario)
            outcome = run_scheduled_monitor(
                target=target,
                provider_mode=args.provider,
                scenario=args.scenario,
                model=args.model,
                base_url=args.base_url,
                ledger_path=args.ledger_path,
            )

    if args.json:
        print(outcome.model_dump_json(indent=2))
    else:
        _print_outcome(outcome, heading=f"CronProof Run ({outcome.scenario})")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger_path)
    if ledger_path.exists() and not args.keep_ledger:
        ledger_path.unlink()

    print("====================================================================")
    print(" CronProof Minion — OpenMinion 0.1.25 Verifiable Watchdog Demo")
    print("====================================================================")

    with LocalFixtureServer() as server:
        # 1. Silent Failure Detection (HTTP 200 text/plain 'OK' instead of JSON)
        silent_out = run_scheduled_monitor(
            target=server.target_for("silent-failure"),
            provider_mode=args.provider,
            scenario="silent-failure",
            model=args.model,
            base_url=args.base_url,
            ledger_path=ledger_path,
        )
        _print_outcome(
            silent_out,
            heading="1/4 SILENT FAILURE DETECTION (HTTP 200 text/plain 'OK')",
        )

        # 2. TraceVault Negative Check: Catch an ungrounded hallucinated handoff summary
        print("\n=== 2/4 TRACEVAULT REVERSE CLAIM-GROUNDING (HALLUCINATION CATCH) ===")
        bad_verdict = build_hallucinated_verdict(silent_out.receipt)
        bad_audit = audit_handoff_grounding(
            probe=silent_out.probe,
            invariants=silent_out.invariants,
            receipt=silent_out.receipt,
            verdict=bad_verdict,
        )
        print(f"Hallucinated Claim: {bad_verdict.handoff_summary}")
        print(f"Fabricated Receipt: {bad_verdict.receipt_hash_prefix} (actual: {silent_out.receipt.receipt_hash[:12]})")
        print(
            f"TraceVault Result : passed={bad_audit.passed} | "
            f"forward_drops={bad_audit.forward_drops} | "
            f"reverse_ungrounded={bad_audit.reverse_ungrounded_claims}"
        )
        for finding in bad_audit.findings:
            print(
                f"  [CAUGHT][{finding.direction}] {finding.claim_or_fact}: {finding.reason}"
            )

        # 3. Stale JSON + Duplicate Content-Length (#1025 resilience)
        stale_out = run_scheduled_monitor(
            target=server.target_for("stale-duplicate-cl"),
            provider_mode="mock" if args.provider == "pollinations" else args.provider,
            scenario="stale-duplicate-cl",
            model=args.model if args.provider != "pollinations" else None,
            base_url=args.base_url if args.provider != "pollinations" else None,
            ledger_path=ledger_path,
        )
        _print_outcome(
            stale_out,
            heading="3/4 STALE JSON + DUPLICATE CONTENT-LENGTH (OPENMINION #1025 GUARD)",
        )

        # 4. Retryable HTTP 429 -> CronScheduler automatic retry -> Healthy Signed Receipt
        retry_out = run_scheduled_monitor(
            target=server.target_for("rate-limited"),
            provider_mode="mock" if args.provider == "pollinations" else args.provider,
            scenario="rate-limited",
            model=args.model if args.provider != "pollinations" else None,
            base_url=args.base_url if args.provider != "pollinations" else None,
            ledger_path=ledger_path,
        )
        _print_outcome(
            retry_out,
            heading="4/4 TRANSIENT HTTP 429 RETRY -> HEALTHY VERIFIED RUN (#1027 GUARD)",
        )

    ok, count, errors = ReceiptLedger(ledger_path).verify()
    print("\n=== LEDGER INTEGRITY VERIFICATION ===")
    print(f"Ledger Path     : {ledger_path}")
    print(f"Receipts Chained: {count}")
    print(f"Chain + HMAC OK : {ok}")
    for err in errors:
        print(f"  ERROR: {err}")
    return 0 if ok else 1


def _cmd_verify_ledger(args: argparse.Namespace) -> int:
    ok, count, errors = ReceiptLedger(args.ledger_path).verify()
    payload: dict[str, Any] = {
        "ledger_path": str(args.ledger_path),
        "verified": ok,
        "receipt_count": count,
        "errors": errors,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Ledger: {args.ledger_path} | verified={ok} | receipts={count}")
        for err in errors:
            print(f"  ERROR: {err}")
    return 0 if ok else 1


def _cmd_check_bugs(_args: argparse.Namespace) -> int:
    print("OpenMinion 0.1.25 Verified Upstream Bug Issues Reported by CronProof Minion:")
    print("  1. #1025 — fetch.head raises ValueError on duplicate/non-integer Content-Length")
    print("     https://github.com/openminion/openminion/issues/1025")
    print("  2. #1026 — CortensorProvider._build_completion_prompt mislabels trailing messages as user:")
    print("     https://github.com/openminion/openminion/issues/1026")
    print("  3. #1027 — CronScheduler._normalize_result overwrites structured error dicts & drops retryable=True")
    print("     https://github.com/openminion/openminion/issues/1027")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cronproof-minion",
        description="Verifiable cron & endpoint watchdog on OpenMinion 0.1.25.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run one scheduled CronProof monitoring cycle.")
    p_run.add_argument(
        "--provider",
        default="mock",
        choices=["mock", "pollinations", "github-models", "cortensor", "cortensor-portal", "openai"],
    )
    p_run.add_argument("--scenario", default="silent-failure", choices=list(SCENARIOS))
    p_run.add_argument("--target-url", default=None)
    p_run.add_argument("--target-name", default=None)
    p_run.add_argument("--expected-status", type=int, default=200)
    p_run.add_argument("--require-key", action="append", default=None)
    p_run.add_argument("--max-latency-ms", type=int, default=3000)
    p_run.add_argument("--max-age-seconds", type=int, default=3600)
    p_run.add_argument("--allow-private-hosts", action="store_true")
    p_run.add_argument("--model", default=None)
    p_run.add_argument("--base-url", default=None)
    p_run.add_argument("--ledger-path", default="cronproof_ledger.jsonl")
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    p_demo = sub.add_parser("demo", help="Run the full 4-scenario CronProof demonstration.")
    p_demo.add_argument(
        "--provider",
        default="mock",
        choices=["mock", "pollinations", "github-models", "cortensor", "cortensor-portal", "openai"],
    )
    p_demo.add_argument("--model", default=None)
    p_demo.add_argument("--base-url", default=None)
    p_demo.add_argument("--ledger-path", default="cronproof_demo_ledger.jsonl")
    p_demo.add_argument("--keep-ledger", action="store_true")
    p_demo.set_defaults(func=_cmd_demo)

    p_ver = sub.add_parser("verify-ledger", help="Verify hash chain and HMAC signatures of a ledger.")
    p_ver.add_argument("--ledger-path", required=True)
    p_ver.add_argument("--json", action="store_true")
    p_ver.set_defaults(func=_cmd_verify_ledger)

    p_bugs = sub.add_parser("check-bugs", help="List upstream OpenMinion 0.1.25 bug reports.")
    p_bugs.set_defaults(func=_cmd_check_bugs)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
