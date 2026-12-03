"""Command-line interface for Cortensor OpenMinion Verifier."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional

from .cortensor_client import CortensorClient, CortensorConfig
from .workflow import (
    BENCHMARK_SCENARIOS,
    BUILDING_BLOCKS_SCORECARD,
    run_verification,
)


def _cmd_run(args: argparse.Namespace) -> int:
    out_path = Path(args.output) if args.output else None
    trace = run_verification(
        scenario_id=args.scenario,
        custom_prompt=args.prompt,
        node_count=args.nodes,
        mode=args.mode,
        approve_handoff=not args.deny_handoff,
        save_trace_path=out_path,
    )
    report = trace["consensus_report"]
    if args.json:
        print(json.dumps(trace, indent=2, ensure_ascii=True))
        return 0

    print("=== Cortensor OpenMinion Verifier ===")
    print(f"Trace ID       : {trace['trace_id']}")
    print(f"Scenario       : {trace['scenario']['title']} ({trace['scenario']['scenario_id']})")
    print(f"Mode           : {trace['execution_mode']} | API mode: {trace['cortensor_health']['api_mode']}")
    print(f"Verdict        : {report['consensus_verdict']} | PoI Passed: {report['poi_passed']}")
    print(
        f"Consensus      : {report['consensus_agreement_pct']}% | "
        f"Quorum: {report['honest_quorum_count']}/{report['total_nodes']} | "
        f"Rubric: {report['overall_rubric_score']}/100"
    )
    print(
        f"Latency        : median={report['median_latency_ms']}ms | "
        f"p95={report['p95_latency_ms']}ms | stdev={report['latency_stdev_ms']}ms"
    )
    print(f"Outliers       : {', '.join(report['outlier_node_ids']) or 'none'}")
    print(f"Handoff Gate   : {trace['handoff_audit']['coordinator_run_state']}")
    if out_path is not None:
        print(f"Saved Trace    : {out_path}")
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    trace_path = Path(args.trace)
    if not trace_path.exists():
        print(f"ERROR: trace file not found: {trace_path}", file=sys.stderr)
        return 1
    data = json.loads(trace_path.read_text(encoding="utf-8"))
    report = data["consensus_report"]
    print(f"Replaying trace {data['trace_id']} ({data['scenario']['title']})")
    print(
        f"  Verdict={report['consensus_verdict']} Agreement={report['consensus_agreement_pct']}% "
        f"Rubric={report['overall_rubric_score']}/100 Outliers={report['outlier_node_ids']}"
    )
    print(f"  Stream events ({len(data['turn_stream'])}): schema=openminion.turn-stream.v1")
    for score in report["node_scores"]:
        flag = " [OUTLIER]" if score["is_outlier"] else " [QUORUM]"
        print(
            f"  - {score['node_id']} (session={score['session_id']}, {score['region']}): "
            f"verdict={score['verdict']} rubric={score['total_rubric_score']}/100 "
            f"sim={score['mean_peer_similarity']} latency={score['latency_ms']}ms{flag}"
        )
    return 0


def _cmd_healthcheck(args: argparse.Namespace) -> int:
    cfg = CortensorConfig.from_env(mode_override=args.mode)
    client = CortensorClient(cfg)
    result = client.healthcheck(probe_network=args.probe_network)
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result["ok"] else 1


def _cmd_audit_sdk(args: argparse.Namespace) -> int:
    del args
    print(json.dumps(BUILDING_BLOCKS_SCORECARD, indent=2, ensure_ascii=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m agent.cli",
        description="Cortensor OpenMinion Verifier — Decentralized Multi-Node PoI Agent",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run a multi-node Proof-of-Inference verification workflow")
    p_run.add_argument(
        "--scenario",
        choices=sorted(BENCHMARK_SCENARIOS.keys()),
        default="cortensor_poi_grounding",
        help="Built-in verification scenario",
    )
    p_run.add_argument("--prompt", default=None, help="Optional custom prompt override")
    p_run.add_argument("--nodes", type=int, default=5, help="Number of Cortensor worker nodes")
    p_run.add_argument(
        "--mode",
        choices=("auto", "live", "offline"),
        default="auto",
        help="Execution mode (defaults to live when CORTENSOR_API_KEY is set, else offline)",
    )
    p_run.add_argument("--deny-handoff", action="store_true", help="Simulate operator denying handoff")
    p_run.add_argument("--output", default=None, help="Path to write JSON run trace")
    p_run.add_argument("--json", action="store_true", help="Emit full trace JSON to stdout")
    p_run.set_defaults(func=_cmd_run)

    p_replay = sub.add_parser("replay", help="Deterministically inspect a recorded JSON run trace")
    p_replay.add_argument("--trace", default="runs/sample_trace.json", help="Path to trace JSON")
    p_replay.set_defaults(func=_cmd_replay)

    p_health = sub.add_parser("healthcheck", help="Run patched Cortensor config & endpoint healthcheck")
    p_health.add_argument("--mode", choices=("auto", "live", "offline"), default="auto")
    p_health.add_argument("--probe-network", action="store_true", help="Send HTTP GET /health in live mode")
    p_health.set_defaults(func=_cmd_healthcheck)

    p_audit = sub.add_parser("audit-sdk", help="Print OpenMinion 0.1.25 building blocks scorecard JSON")
    p_audit.set_defaults(func=_cmd_audit_sdk)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
