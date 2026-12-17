#!/usr/bin/env python3
"""Zero-key deterministic demo of cortensor-router-auditor on OpenMinion 0.1."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cortensor_router_auditor.config import AuditorSettings
from cortensor_router_auditor.workflow import run_router_audit

SAMPLE_BLOATED_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "submit_task",
            "parameters": {
                "type": "object",
                "$defs": {
                    "TaskCondition": {
                        "type": "object",
                        "properties": {"field": {"type": "string"}, "op": {"type": "string"}},
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "parameters": {
                "type": "object",
                "$defs": {
                    "TaskCondition": {
                        "type": "object",
                        "properties": {"field": {"type": "string"}, "op": {"type": "string"}},
                    }
                },
            },
        },
    },
]


def main() -> int:
    settings = AuditorSettings(provider_mode="echo")
    out_dir = ROOT / ".demo_artifacts"
    result = run_router_audit(
        "http://127.0.0.1:8080/api/v2/completions",
        settings=settings,
        tool_schemas=SAMPLE_BLOATED_TOOLS,
        ledger_path=out_dir / "demo_ledger.db",
        packet_out_path=out_dir / "demo_audit_packet.md",
        approve_packet=True,
    )
    print(json.dumps({
        "mode": settings.describe(),
        "probe": result.probe.model_dump(),
        "schema_metrics": result.schema_metrics.model_dump(),
        "verdict": result.verdict.model_dump(),
        "review": result.review.model_dump(),
        "packet_path": result.packet_path,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
