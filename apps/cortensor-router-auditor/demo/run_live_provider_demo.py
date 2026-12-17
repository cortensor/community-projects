#!/usr/bin/env python3
"""Live-model + real endpoint audit demo for Cortensor Hackathon #5.

Runs real OpenMinion 0.1 Agent turns (READ_ONLY tools -> typed AuditVerdict ->
bounded subagent reviewer -> WRITE_SAFE approval-gated packet) against a real
inference endpoint and saves redacted verifiable evidence into examples/.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cortensor_router_auditor.config import load_dotenv_secrets_into_env, settings_from_env
from cortensor_router_auditor.workflow import run_router_audit


def main() -> int:
    # Search upward for optional .secrets/env.local without ever printing secret values
    for candidate in [
        ROOT.parent.parent.parent.parent / ".secrets" / "env.local",
        ROOT / ".env",
    ]:
        if candidate.exists():
            load_dotenv_secrets_into_env(candidate)
            break

    settings = settings_from_env()
    target_url = os.environ.get("CORTENSOR_API_URL") or settings.base_url
    examples_dir = ROOT / "examples"
    examples_dir.mkdir(parents=True, exist_ok=True)

    sample_tools = [
        {
            "type": "function",
            "function": {
                "name": "probe_endpoint",
                "parameters": {
                    "type": "object",
                    "$defs": {
                        "TaskCondition": {"type": "object", "properties": {"id": {"type": "string"}}}
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "check_audit_history",
                "parameters": {
                    "type": "object",
                    "$defs": {
                        "TaskCondition": {"type": "object", "properties": {"id": {"type": "string"}}}
                    },
                },
            },
        },
    ]

    result = run_router_audit(
        target_url,
        settings=settings,
        tool_schemas=sample_tools,
        ledger_path=examples_dir / "live_ledger.db",
        packet_out_path=examples_dir / "live_audit_packet.md",
        approve_packet=True,
    )

    receipt = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider_description": settings.describe(),
        "target_url": target_url,
        "probe": result.probe.model_dump(),
        "schema_metrics": result.schema_metrics.model_dump(),
        "verdict": result.verdict.model_dump(),
        "review": result.review.model_dump(),
        "ledger_digest": result.ledger_digest,
        "telemetry": result.telemetry,
    }
    (examples_dir / "live_run_receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
