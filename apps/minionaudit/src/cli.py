"""CLI entrypoint for MinionAudit (audit-trace, verify-poi, serve)."""

from __future__ import annotations

import argparse
import json
import sys

from src.cortensor_router import simulate_cortensor_session
from src.openminion_trace import audit_openminion_trace, get_trace_preset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="minionaudit", description="MinionAudit — OpenMinion 0.1 & Cortensor PoI Auditor")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit-trace", help="Audit an OpenMinion 0.1 trace preset")
    p_audit.add_argument("--preset", default="safe_eval", choices=["safe_eval", "byzantine_drift", "injection_loop"])

    p_poi = sub.add_parser("verify-poi", help="Run Cortensor multi-miner PoI simulation")
    p_poi.add_argument("--miners", type=int, default=5)
    p_poi.add_argument("--byzantine-pct", type=int, default=20)
    p_poi.add_argument("--threshold", type=float, default=0.65)

    p_srv = sub.add_parser("serve", help="Start MinionAudit web studio & MCP server")
    p_srv.add_argument("--port", type=int, default=8840)

    args = parser.parse_args(argv)

    if args.command == "audit-trace":
        print(json.dumps(audit_openminion_trace(get_trace_preset(args.preset)), indent=2))
        return 0

    if args.command == "verify-poi":
        print(
            json.dumps(
                simulate_cortensor_session(
                    miner_count=args.miners,
                    byzantine_rate_pct=args.byzantine_pct,
                    similarity_threshold=args.threshold,
                ),
                indent=2,
            )
        )
        return 0

    if args.command == "serve":
        from src.server import run_server

        run_server(port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
