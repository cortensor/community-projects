#!/usr/bin/env python3
"""Run a live Triage Minion turn against the free gateway, with request pacing.

The pacing proxy exists only because the key-less demo gateway allows one reply
per 45 seconds. With a paid key, Cortensor Portal, or Ollama, run
``python -m minion_triage ...`` directly and skip this script.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from minion_triage import gateway_pacing  # noqa: E402
from minion_triage import cli  # noqa: E402

PORT = 8097


def make_config(source: Path, target: Path, port: int = PORT) -> Path:
    config = json.loads(source.read_text(encoding="utf-8"))
    base_url = f"http://127.0.0.1:{port}/v1"
    config["providers"]["openai"]["base_url"] = base_url
    config["providers"]["openai"]["model"] = "openai-fast"
    config["providers"]["openai"]["tool_call_strategy"] = "native"
    for agent in config["agents"].values():
        for connection in (agent.get("model_connections") or {}).values():
            connection.setdefault("provider_config_overrides", {})["base_url"] = base_url
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(config, indent=1), encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-config", default=os.environ.get("OPENMINION_BASE_CONFIG", ""))
    parser.add_argument("--out-config", default=str(PROJECT_ROOT / "state" / "paced-agents.json"))
    parser.add_argument("--log", default=str(PROJECT_ROOT / "runs" / "gateway-requests.jsonl"))
    parser.add_argument("args", nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    if not opts.source_config:
        parser.error("--source-config or OPENMINION_BASE_CONFIG is required")
    config_path = make_config(Path(opts.source_config).expanduser(), Path(opts.out_config))
    server, pacer = gateway_pacing.start(log_path=Path(opts.log))
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "sk-minion-triage-pacing")
    argv = [arg for arg in opts.args if arg != "--"]
    if "--config" not in argv:
        argv = ["--config", str(config_path), *argv]
    try:
        return cli.main(argv)
    finally:
        server.shutdown()
        if pacer.records:
            for record in pacer.records:
                print(f"[gateway] {record}")


if __name__ == "__main__":
    raise SystemExit(main())
