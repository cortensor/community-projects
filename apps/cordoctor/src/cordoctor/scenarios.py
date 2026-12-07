"""Repeatable Cortensor & OpenMinion broken-workspace fixtures for demos and tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

SCENARIOS: dict[str, dict[str, str]] = {
    "cortensor-router-broken": {
        "title": "Cortensor Router Completion Session & Timeout Misconfiguration",
        "description": (
            "Simulates a Cortensor builder switching to local cortensor-router "
            "(/api/v2/completions) with session_id=0, insufficient timeout headroom "
            "(60s vs 300s precommit), non-portable storage.path, and EMPTY_URN_CONTENT logs."
        ),
    },
    "secret-leak-and-storage-crash": {
        "title": "Plaintext API Key Leak + OpenMinion 0.1.22 Empty storage.path SQLite Crash",
        "description": (
            "Simulates a builder workspace with a dummy plaintext API key inside agents.json, "
            "an unignored .env file, empty enabled_channels, and storage.path='' triggering "
            "sqlite3.OperationalError."
        ),
    },
    "portal-timeout-and-policy": {
        "title": "Cortensor Portal Aggressive Gateway Timeout & Policy Confirmation Stall",
        "description": (
            "Simulates a Cortensor Portal workspace failing with premature TurnTimeoutError "
            "(api_turn_timeout_seconds=8s on multi-call BrainRunner turns) and unapproved "
            "write @tool stalls."
        ),
    },
    "poi-consensus-drift": {
        "title": "Cortensor Router v2 PoI Consensus Drift & Quarantine Remediation",
        "description": (
            "Simulates a Cortensor Router v2 deployment experiencing Byzantine/drifting miner "
            "outputs across redundant PoI rounds (cosine agreement < 0.75) alongside missing "
            "session_id and .gitignore gaps, requiring approval-gated SHA-256 router quarantine."
        ),
    },
}


def materialize_scenario(scenario_name: str, target_dir: str | Path) -> Path:
    """Create a fresh, isolated broken workspace fixture at target_dir."""
    if scenario_name not in SCENARIOS:
        raise ValueError(
            f"Unknown scenario {scenario_name!r}. Valid: {sorted(SCENARIOS)}"
        )

    ws = Path(target_dir).expanduser().resolve()
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "logs").mkdir(parents=True, exist_ok=True)

    if scenario_name == "cortensor-router-broken":
        cfg: dict[str, Any] = {
            "default_agent": "cortensor-builder",
            "enabled_channels": ["console"],
            "enabled_plugins": ["validate"],
            "gateway": {
                "host": "127.0.0.1",
                "port": 18789,
                "api_turn_timeout_seconds": 90,
            },
            "agents": {
                "cortensor-builder": {
                    "name": "cortensor-builder",
                    "provider": "cortensor",
                    "default_channel": "console",
                    "role": "Cortensor Mainnet Alpha Agent",
                }
            },
            "providers": {
                "cortensor": {
                    "api_key": "",
                    "api_key_env": "CORTENSOR_API_KEY",
                    "api_mode": "cortensor_completion",
                    "base_url": "http://127.0.0.1:8080/api/v2/completions",
                    "model": "gpt-oss-20b",
                    "session_id": 0,
                    "session_ids": [],
                    "dedicated_session_ids": [],
                    "ephemeral_session_ids": [],
                    "precommit_timeout_seconds": 300,
                    "timeout_seconds": 60,
                    "transport_timeout_buffer_seconds": 10,
                    "tool_call_strategy": "hybrid",
                }
            },
            "storage": {
                "backend": "sqlite",
                "path": "/Users/alice/.openminion/state/openminion.db",
            },
        }
        (ws / "agents.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        (ws / ".env").write_text(
            "CORTENSOR_API_KEY=cor_demo_placeholder_not_real\nCORTENSOR_SESSION_ID=7\n",
            encoding="utf-8",
        )
        (ws / ".gitignore").write_text("__pycache__/\n.venv/\n", encoding="utf-8")
        (ws / "logs" / "cortensor-router.log").write_text(
            "2026-11-15T10:14:02Z ERROR health.probe id=provider.cortensor.session_id "
            "status=fail Cortensor completion mode requires at least one valid session id\n"
            "2026-11-15T10:15:44Z WARN llm.cortensor code=EMPTY_URN_CONTENT "
            "miner off-chain URN fetch returned empty body on attempt=2 trace_id=9f31a2c0\n"
            "2026-11-15T10:16:45Z ERROR ingress.timeout TurnTimeoutError: provider timeout_seconds=60 "
            "exceeded before precommit_timeout_seconds=300 completed\n",
            encoding="utf-8",
        )

    elif scenario_name == "secret-leak-and-storage-crash":
        cfg = {
            "default_agent": "research-minion",
            "enabled_channels": [],
            "enabled_plugins": ["validate"],
            "gateway": {
                "host": "127.0.0.1",
                "port": 18789,
                "api_turn_timeout_seconds": 60,
            },
            "agents": {
                "research-minion": {
                    "name": "research-minion",
                    "provider": "openai",
                    "default_channel": "console",
                }
            },
            "providers": {
                "openai": {
                    "api_key": "sk-FAKE_DEMO_LEAKED_CREDENTIAL_123456",
                    "api_key_env": "OPENAI_COMPATIBLE_API_KEY",
                    "base_url": "https://api.openai.com/v1",
                    "model": "gpt-4.1-mini",
                }
            },
            "storage": {
                "backend": "sqlite",
                "path": "",
            },
        }
        (ws / "agents.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        (ws / ".env").write_text("DEBUG=1\n", encoding="utf-8")
        (ws / "logs" / "runtime.log").write_text(
            "2026-11-15T11:02:11Z ERROR storage.sqlite sqlite3.OperationalError: "
            "unable to open database file (storage.path='' resolved to directory)\n"
            "2026-11-15T11:02:12Z ERROR health.probe id=channels.enabled "
            "No enabled channels configured\n",
            encoding="utf-8",
        )

    elif scenario_name == "portal-timeout-and-policy":
        cfg = {
            "default_agent": "portal-agent",
            "enabled_channels": ["slack"],
            "enabled_plugins": ["validate"],
            "gateway": {
                "host": "127.0.0.1",
                "port": 18789,
                "api_turn_timeout_seconds": 8,
            },
            "agents": {
                "portal-agent": {
                    "name": "portal-agent",
                    "provider": "openai",
                    "default_channel": "console",
                    "model_connections": {
                        "cortensor-portal": {
                            "default": True,
                            "provider": "openai",
                            "models": ["oss-20b"],
                            "provider_config_overrides": {
                                "api_key": "",
                                "api_key_env": "CORTENSOR_API_KEY",
                                "base_url": "https://api.cortensor.app/v1",
                            },
                        }
                    },
                }
            },
            "providers": {
                "openai": {
                    "api_key": "",
                    "api_key_env": "CORTENSOR_API_KEY",
                    "base_url": "https://api.cortensor.app/v1",
                    "model": "oss-20b",
                }
            },
            "storage": {
                "backend": "sqlite",
                "path": "state/openminion.db",
            },
        }
        (ws / "agents.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        (ws / ".env").write_text("CORTENSOR_API_KEY=cor_portal_placeholder\n", encoding="utf-8")
        (ws / ".gitignore").write_text(".env\n.openminion/\n", encoding="utf-8")
        (ws / "logs" / "portal.log").write_text(
            "2026-11-15T12:20:09Z WARN gateway TurnTimeoutError after 8.0s during "
            "multi-call BrainRunner turn (llm_calls=4)\n"
            "2026-11-15T12:21:30Z INFO policy respond_kind=policy_confirmation_prompt "
            "bare @tool paused awaiting operator approval\n"
            "2026-11-15T12:22:10Z WARN httpx HTTP/1.1 429 Too Many Requests (Retry-After: 5)\n",
            encoding="utf-8",
        )

    elif scenario_name == "poi-consensus-drift":
        cfg = {
            "default_agent": "cortensor-poi-guard",
            "enabled_channels": ["console"],
            "enabled_plugins": ["validate"],
            "gateway": {
                "host": "127.0.0.1",
                "port": 18789,
                "api_turn_timeout_seconds": 120,
            },
            "agents": {
                "cortensor-poi-guard": {
                    "name": "cortensor-poi-guard",
                    "provider": "cortensor",
                    "default_channel": "console",
                    "role": "Cortensor Mainnet Alpha PoI Monitored Agent",
                }
            },
            "providers": {
                "cortensor": {
                    "api_key": "",
                    "api_key_env": "CORTENSOR_API_KEY",
                    "api_mode": "cortensor_completion",
                    "base_url": "http://127.0.0.1:8080/api/v2/completions",
                    "model": "gpt-oss-20b",
                    "session_id": 0,
                    "session_ids": [],
                    "dedicated_session_ids": [],
                    "ephemeral_session_ids": [],
                    "precommit_timeout_seconds": 300,
                    "timeout_seconds": 420,
                    "transport_timeout_buffer_seconds": 30,
                    "tool_call_strategy": "hybrid",
                }
            },
            "storage": {
                "backend": "sqlite",
                "path": "state/openminion.db",
            },
        }
        (ws / "agents.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        (ws / ".env").write_text(
            "CORTENSOR_API_KEY=cor_demo_placeholder_not_real\nCORTENSOR_SESSION_ID=7\n",
            encoding="utf-8",
        )
        (ws / ".gitignore").write_text("__pycache__/\n.venv/\n", encoding="utf-8")
        (ws / "logs" / "poi-router.log").write_text(
            "2026-12-06T10:12:01Z WARN llm.cortensor code=EMPTY_URN_CONTENT "
            "miner off-chain URN payload empty on round=2\n"
            "2026-12-06T10:12:08Z ERROR health.probe id=provider.cortensor.session_id "
            "Cortensor completion mode requires at least one valid session id\n",
            encoding="utf-8",
        )

    return ws
