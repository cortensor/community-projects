"""Run one triage turn against the scripted model and print the request chain."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from scripted_model import LOG, serve  # noqa: E402
from minion_triage import cli  # noqa: E402

BASE = Path(os.environ.get("OPENMINION_BASE_CONFIG", "")).expanduser()


def make_config() -> Path:
    data = json.loads(BASE.read_text(encoding="utf-8"))
    data["providers"]["openai"]["base_url"] = "http://127.0.0.1:8096/v1"
    data["providers"]["openai"]["model"] = "scripted"
    data["providers"]["openai"]["tool_call_strategy"] = "native"
    for agent in data["agents"].values():
        for connection in (agent.get("model_connections") or {}).values():
            connection.setdefault("provider_config_overrides", {})["base_url"] = "http://127.0.0.1:8096/v1"
    out = ROOT / "tmp" / "scripted-agents.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return out


def main() -> int:
    config = make_config()
    server = serve()
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "sk-scripted")
    try:
        code = cli.main(["--root", str(ROOT / "tmp" / "scripted-root"), "--config", str(config),
                         "--session", "scripted-1", "triage", "--limit", "5", "--approve-labels", "deny"])
    finally:
        server.shutdown()
    for row in LOG:
        print("REQ", json.dumps(row, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
