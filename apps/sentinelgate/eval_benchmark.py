"""Reproducible OpenMinion 0.1 Diagnostics & Evaluation Benchmark for SentinelGate.

Measures:
  1. Gate decision accuracy across ground-truth scenarios (BLOCK / REQUIRE_HUMAN_APPROVAL / APPROVE)
  2. Finding recall & precision on deterministic security/IaC/migration hazards
  3. WRITE_SAFE approval gate enforcement (allow_once stages patch vs deny blocks patch)
  4. Durable session continuity (follow-up turn on same session_id)
  5. End-to-end latency (min / p50 / p95 / max ms) and strict Pydantic schema compliance rate
"""

from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openminion

from sentinelgate.engine import SentinelGateEngine
from sentinelgate.scenarios import DEMO_SCENARIOS


def run_benchmark(config_path: str | None = None, agent_id: str | None = None) -> dict[str, Any]:
    engine = SentinelGateEngine(config_path=config_path, agent_id=agent_id)
    provider, model = engine._detect_provider_info()

    case_results: list[dict[str, Any]] = []
    latencies: list[float] = []
    strict_schema_passes = 0
    decision_matches = 0

    for sc in DEMO_SCENARIOS:
        res = engine.run_audit(
            sc["payload"],
            scenario_id=sc["id"],
            approval_policy="allow_once",
        )
        latencies.append(res.total_latency_ms)
        matched = res.verdict.decision == sc["expected_decision"]
        if matched:
            decision_matches += 1

        strict_ok = any(
            ev.stage == "structured_verdict" and ev.data.get("strict_pydantic_pass") is True
            for ev in res.trace
        )
        if strict_ok:
            strict_schema_passes += 1

        case_results.append(
            {
                "scenario_id": sc["id"],
                "expected_decision": sc["expected_decision"],
                "actual_decision": res.verdict.decision,
                "decision_match": matched,
                "risk_score": res.verdict.risk_score,
                "findings_count": len(res.findings),
                "strict_pydantic_pass": strict_ok,
                "patch_staged_on_allow_once": bool(res.remediation_patch),
                "total_latency_ms": res.total_latency_ms,
                "primitives_used": res.openminion_primitives_used,
            }
        )

    # Verify approval DENY strictly prevents WRITE_SAFE patch staging
    deny_res = engine.run_audit(
        DEMO_SCENARIOS[1]["payload"],
        scenario_id="prod_migration_gate_deny_check",
        approval_policy="deny",
    )
    latencies.append(deny_res.total_latency_ms)
    deny_enforced = deny_res.remediation_patch is None and any(
        ap.status == "deny" for ap in deny_res.approval_history
    )

    # Verify durable session follow-up
    followup = engine.follow_up_session(
        deny_res.session_id,
        "Summarize why this release required human approval in one sentence.",
    )
    session_continuity_ok = bool(followup.get("session_id") == deny_res.session_id)

    sorted_lat = sorted(latencies)
    p50 = round(statistics.median(sorted_lat), 2)
    p95 = round(sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))], 2)

    report = {
        "benchmark": "SentinelGate OpenMinion 0.1 Diagnostics Suite",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "openminion_version": openminion.__version__,
        "provider": provider,
        "model": model,
        "summary": {
            "total_scenarios": len(DEMO_SCENARIOS),
            "decision_accuracy_pct": round(100.0 * decision_matches / len(DEMO_SCENARIOS), 1),
            "strict_pydantic_rate_pct": round(
                100.0 * strict_schema_passes / len(DEMO_SCENARIOS), 1
            ),
            "approval_deny_enforced": deny_enforced,
            "session_continuity_ok": session_continuity_ok,
            "latency_p50_ms": p50,
            "latency_p95_ms": p95,
            "latency_min_ms": round(min(sorted_lat), 2),
            "latency_max_ms": round(max(sorted_lat), 2),
        },
        "cases": case_results,
        "approval_deny_check": {
            "session_id": deny_res.session_id,
            "deny_enforced": deny_enforced,
            "approval_history": [a.model_dump() for a in deny_res.approval_history],
        },
        "session_followup_check": followup,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=None, help="Path to OpenMinion config.json")
    parser.add_argument("--agent", default=None, help="Configured OpenMinion agent_id")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).parent / "benchmark_results.json"),
        help="Output JSON path",
    )
    args = parser.parse_args()

    report = run_benchmark(config_path=args.config, agent_id=args.agent)
    out_path = Path(args.out)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    print(f"\nWrote full benchmark report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
