"""CLI entry point for cortensor-router-auditor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_dotenv_secrets_into_env, settings_from_env
from .workflow import run_router_audit


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a Cortensor router or OpenAI-compatible inference endpoint using OpenMinion 0.1.")
    parser.add_argument("--target", default="https://api.deepseek.com/v1", help="Endpoint URL to audit.")
    parser.add_argument("--provider", choices=["echo", "openai", "cortensor"], default=None, help="OpenMinion provider mode.")
    parser.add_argument("--env-file", default=None, help="Optional env.local file to load API keys into memory.")
    parser.add_argument("--ledger", default=".auditor_data/audit_ledger.db", help="SQLite ledger path.")
    parser.add_argument("--out-packet", default=None, help="Optional markdown report path.")
    parser.add_argument("--approve", action="store_true", help="Approve WRITE_SAFE packet creation.")
    args = parser.parse_args()

    if args.env_file:
        load_dotenv_secrets_into_env(Path(args.env_file))

    settings = settings_from_env(args.provider)
    result = run_router_audit(
        args.target,
        settings=settings,
        ledger_path=Path(args.ledger),
        packet_out_path=Path(args.out_packet) if args.out_packet else None,
        approve_packet=args.approve,
    )
    print(json.dumps({
        "provider": settings.describe(),
        "probe": result.probe.model_dump(),
        "schema_metrics": result.schema_metrics.model_dump(),
        "verdict": result.verdict.model_dump(),
        "review": result.review.model_dump(),
        "ledger_digest": result.ledger_digest,
        "packet_path": result.packet_path,
        "telemetry": result.telemetry,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
