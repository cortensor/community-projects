#!/usr/bin/env python3
"""Write demo/agents.json preconfigured for the NEAR AI Cloud deepseek endpoint.

The config never contains the API key. OpenMinion resolves
``api_key_env: NEAR_API_KEY`` at runtime, so export NEAR_API_KEY before running.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

NEAR_BASE_URL = "https://cloud-api.near.ai/v1"
NEAR_MODEL = "deepseek/deepseek-v4.1-flash-1017"


def build_config(data_root: Path) -> dict:
    return {
        "action_policy": {
            "mode": "auto",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [],
        },
        "agents": {
            "openminion": {
                "default_channel": "console",
                "name": "openminion",
                "provider": "openai",
                "role": "",
                "system_prompt": "",
                "thinking": "",
            }
        },
        "enabled_channels": ["console"],
        "enabled_plugins": ["validate"],
        "providers": {
            "openai": {
                "api_key": "",
                "api_key_env": "NEAR_API_KEY",
                "base_url": NEAR_BASE_URL,
                "enable_vision_input": False,
                "http_connection_reuse_enabled": True,
                "max_tokens": 2048,
                "model": NEAR_MODEL,
                "provider_identity": {},
                "temperature": 0.2,
                "timeout_seconds": 120,
                "tool_call_strategy": "hybrid",
            }
        },
        "runtime": {
            "debug_enabled": True,
            "demo_mode": False,
            "memory_enabled": True,
            "process_mode": "daemon",
        },
        "security": {
            "tool_policy": {
                "default_required_scopes": ["tool.execute"],
                "internal_actor_scopes": [],
                "max_budget_cost_per_run": 320,
                "max_calls_per_run": 160,
                "max_calls_per_tool": 80,
            }
        },
        "storage": {"backend": "sqlite", "path": str(data_root / "state" / "openminion.db")},
    }


def main() -> int:
    demo_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "demo").resolve()
    demo_dir.mkdir(parents=True, exist_ok=True)
    data_root = demo_dir / "data"
    config = build_config(data_root)
    target = demo_dir / "agents.json"
    target.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
    print(f"wrote {target} (0600) with provider openai -> {NEAR_BASE_URL} model {NEAR_MODEL}")
    print("export NEAR_API_KEY before running shrinkray; no key was written to the config")
    return 0


if __name__ == "__main__":
    sys.exit(main())
