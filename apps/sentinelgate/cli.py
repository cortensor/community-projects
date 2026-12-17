"""SentinelGate CLI — run OpenMinion 0.1 governed release audits from the terminal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sentinelgate.engine import SentinelGateEngine
from sentinelgate.scenarios import SCENARIOS_BY_ID


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SentinelGate — Governed Multi-Agent Release Gatekeeper on OpenMinion 0.1"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit", help="Run a governed multi-agent release audit")
    p_audit.add_argument(
        "--scenario",
        choices=list(SCENARIOS_BY_ID.keys()),
        default="supply_chain_leak",
        help="Built-in demo scenario to audit",
    )
    p_audit.add_argument(
        "--file",
        default=None,
        help="Optional path to a diff/code/IaC file to audit instead of a preset scenario",
    )
    p_audit.add_argument(
        "--approval",
        choices=("allow_once", "deny"),
        default="allow_once",
        help="Operator decision for WRITE_SAFE remediation handoff",
    )
    p_audit.add_argument("--config", default=None, help="Path to OpenMinion config.json")
    p_audit.add_argument("--agent", default=None, help="Configured OpenMinion agent_id")
    p_audit.add_argument("--session", default=None, help="Durable session_id to reuse")
    p_audit.add_argument("--json-out", default=None, help="Write full AuditRunResult JSON to path")

    p_serve = sub.add_parser("serve", help="Launch the SentinelGate live Web UI & Trace Inspector")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8080)

    args = parser.parse_args()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("sentinelgate.server:app", host=args.host, port=args.port, reload=False)
        return 0

    if args.file:
        payload = Path(args.file).read_text(encoding="utf-8")
        scenario_id = None
    else:
        payload = SCENARIOS_BY_ID[args.scenario]["payload"]
        scenario_id = args.scenario

    engine = SentinelGateEngine(config_path=args.config, agent_id=args.agent)

    def _print_ev(ev) -> None:
        lat = f" ({ev.latency_ms:.1f}ms)" if ev.latency_ms is not None else ""
        scope = f"[{ev.scope}]" if ev.scope else ""
        print(f"  #{ev.seq:02d} {scope:12s} {ev.actor}: {ev.message}{lat}")

    print(f"\n=== SentinelGate Audit (scenario={scenario_id or args.file}, approval={args.approval}) ===")
    result = engine.run_audit(
        payload,
        session_id=args.session,
        scenario_id=scenario_id,
        approval_policy=args.approval,
        on_event=_print_ev,
    )

    print("\n--- ReleaseVerdict (Pydantic) ---")
    print(result.verdict.model_dump_json(indent=2))
    print(f"\nFindings: {len(result.findings)} | Total Latency: {result.total_latency_ms} ms")
    print(f"Primitives exercised: {', '.join(result.openminion_primitives_used)}")
    if result.remediation_patch:
        print(f"WRITE_SAFE Patch Staged: YES ({len(result.remediation_patch)} bytes)")
    else:
        print("WRITE_SAFE Patch Staged: NO (clean release or denied by operator)")

    if args.json_out:
        Path(args.json_out).write_text(result.model_dump_json(indent=2), encoding="utf-8")
        print(f"Saved full audit artifact to {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
