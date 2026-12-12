"""Portable, secret-free OpenMinion agents.json profile generators."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "cortensor-portal": {
        "runtime_provider": "openai",
        "provider_key": "openai",
        "api_key_env": "CORTENSOR_API_KEY",
        "base_url": "https://api.cortensor.app/v1",
        "default_model": "oss-20b",
        "timeout_seconds": 180,
        "tool_call_strategy": "hybrid",
    },
    "cortensor-router": {
        "runtime_provider": "cortensor",
        "provider_key": "cortensor",
        "api_key_env": "CORTENSOR_API_KEY",
        "base_url": "http://127.0.0.1:8080/api/v2/completions",
        "default_model": "gpt-oss-20b",
        "timeout_seconds": 420,
        "tool_call_strategy": "hybrid",
    },
    "openrouter": {
        "runtime_provider": "openrouter",
        "provider_key": "openrouter",
        "api_key_env": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4.1-mini",
        "timeout_seconds": 90,
        "tool_call_strategy": "hybrid",
    },
    "openai": {
        "runtime_provider": "openai",
        "provider_key": "openai",
        "api_key_env": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "timeout_seconds": 90,
        "tool_call_strategy": "native",
    },
    "gemini": {
        "runtime_provider": "openai",
        "provider_key": "openai",
        "api_key_env": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "timeout_seconds": 90,
        "tool_call_strategy": "native",
    },
    "ollama": {
        "runtime_provider": "ollama",
        "provider_key": "ollama",
        "api_key_env": "OLLAMA_API_KEY",
        "base_url": "http://127.0.0.1:11434",
        "default_model": "llama3.1",
        "timeout_seconds": 120,
        "tool_call_strategy": "fallback",
    },
    "echo": {
        "runtime_provider": "echo",
        "provider_key": "echo",
        "api_key_env": "",
        "base_url": "",
        "default_model": "echo",
        "timeout_seconds": 30,
        "tool_call_strategy": "fallback",
    },
}


def build_portable_config(
    provider_preset: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
    agent_id: str = "auditor",
    storage_path: str = ".openminion/state/openminion.db",
) -> dict[str, Any]:
    """Generate a portable, secret-free OpenMinion 0.1.26 agents.json payload."""
    if provider_preset not in PRESETS:
        raise ValueError(
            f"Unsupported preset {provider_preset!r}. Choose one of: {sorted(PRESETS)}"
        )
    spec = PRESETS[provider_preset]
    chosen_model = model or spec["default_model"]
    chosen_url = base_url or spec["base_url"]
    runtime_provider = spec["runtime_provider"]

    cfg: dict[str, Any] = {
        "default_agent": agent_id,
        "action_policy": {
            "mode": "auto",
            "allow_read_only_without_prompt": True,
            "default_action": "require_confirm",
            "rules": [],
        },
        "agents": {
            agent_id: {
                "name": agent_id,
                "provider": runtime_provider,
                "default_channel": "console",
                "role": "Evidence-gated OpenMinion & Cortensor security auditor",
            }
        },
        "providers": {},
        "storage": {
            "backend": "sqlite",
            "path": storage_path,
        },
    }

    if runtime_provider != "echo":
        provider_block: dict[str, Any] = {
            "api_key": "",
            "api_key_env": spec["api_key_env"],
            "base_url": chosen_url,
            "model": chosen_model,
            "temperature": 0.1,
            "max_tokens": 1600,
            "timeout_seconds": spec["timeout_seconds"],
            "tool_call_strategy": spec["tool_call_strategy"],
        }
        if runtime_provider == "cortensor":
            provider_block.update(
                {
                    "api_mode": "auto",
                    "session_id": 1,
                    "precommit_timeout_seconds": 300,
                    "empty_result_max_attempts": 3,
                }
            )
        cfg["providers"][spec["provider_key"]] = provider_block

    return cfg


def write_portable_config(
    output_path: str | Path,
    provider_preset: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
    agent_id: str = "auditor",
    storage_path: str = ".openminion/state/openminion.db",
) -> Path:
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = build_portable_config(
        provider_preset,
        model=model,
        base_url=base_url,
        agent_id=agent_id,
        storage_path=storage_path,
    )
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return dest
