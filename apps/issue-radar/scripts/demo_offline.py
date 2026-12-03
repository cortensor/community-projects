#!/usr/bin/env python3
"""Offline, deterministic demo: a real triage turn against a mock model.

No network, no API key, ~10 seconds. The model's reply is scripted (one valid
`submit_triage` call built from the snapshot), so this proves the pipeline — briefs,
tool validation, store, report — without depending on a free-tier provider being up.
The end-to-end model-backed run is `./scripts/demo.sh`; this is the one a judge can
run anywhere.

    PYTHONPATH=src:probes .venv/bin/python scripts/demo_offline.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "probes"))

from mock_provider import MockProvider  # noqa: E402

DECISION = {
    "number": 922,
    "category": "bug",
    "severity": "P2",
    "area": "config",
    "confidence": 0.92,
    "rationale": (
        "The report gives a reproducible config shape and version, and the failure is in "
        "profile identity resolution during the first run."
    ),
    "suggested_reply": (
        "Thanks for the precise reproduction. A profile key/name mismatch should not make "
        "the first run fail; we will look at how profile identity is resolved and fix the "
        "lookup."
    ),
    "needs_info": False,
}


def main() -> int:
    out_dir = ROOT / "artifacts"
    out_dir.mkdir(exist_ok=True)
    db = ROOT / "var" / "offline-demo.db"
    db.parent.mkdir(exist_ok=True)
    if db.exists():
        db.unlink()

    def responder(payload: dict) -> dict:
        """Reply with the decision only on the triage turn.

        The runtime makes a few internal calls first (freshness, entry); answering
        those with a tool call would hand the decision to the wrong turn. The triage
        turn is the one whose request carries `submit_triage` and the batch briefs.
        """
        tool_names = [t["function"]["name"] for t in payload.get("tools", [])]
        text = json.dumps(payload.get("messages", []))
        if "submit_triage" in tool_names and "BATCH BRIEFS" in text:
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "submit_triage",
                            "arguments": json.dumps({"decisions": [DECISION]}),
                        },
                    }
                ],
            }
        return {"role": "assistant", "content": "ok"}

    with MockProvider(responder=responder) as mock:
        # Start from the shipped config so the action policy (submit_triage auto,
        # propose_label ask) is exercised exactly as in a real run; only the provider
        # and the log level change.
        config = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
        config["providers"]["openai"].update(
            {
                "model": "scripted-mock",
                "base_url": mock.base_url,
                "api_key": "offline",
                "timeout_seconds": 15,
            }
        )
        config["runtime"]["log_level"] = "ERROR"
        config["runtime"]["memory_enabled"] = False
        config_path = ROOT / "var" / "agents.offline.json"
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

        env = dict(os.environ, PYTHONPATH=f"{ROOT / 'src'}:{ROOT / 'probes'}")
        cmd = [
            sys.executable,
            "-m",
            "issue_radar.cli",
            "--config",
            str(config_path),
            "--db",
            str(db),
            "--out",
            str(out_dir),
            "triage",
            "--snapshot",
            str(ROOT / "examples" / "snapshot.json"),
            "--limit",
            "1",
        ]
        print("== offline triage: one scripted model turn against examples/snapshot.json ==")
        result = subprocess.run(cmd, cwd=ROOT, env=env, text=True)
        print(f"== provider requests served by the mock: {len(mock.requests)} ==")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
