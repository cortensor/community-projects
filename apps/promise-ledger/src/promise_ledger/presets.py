"""Provider presets that write per-preset agents.json without mutating global providers.*."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TURN_TIMEOUT_S: dict[str, float] = {
    "gemini": 180.0,
    "groq": 180.0,
    "cerebras": 180.0,
    "openrouter": 180.0,
    "cortensor-portal": 900.0,
    "cortensor-router": 900.0,
    "offline-fake": 60.0,
}


@dataclass(frozen=True)
class PresetSpec:
    """Provider connection metadata scoped to model_connections.provider_config_overrides."""

    name: str
    provider: str
    default_model: str
    api_key_env: str
    base_url: str | None = None
    provider_identity: dict[str, str] | None = None


PRESETS: dict[str, PresetSpec] = {
    "gemini": PresetSpec(
        name="gemini",
        provider="openai",
        default_model="gemini-3.5-flash-lite",
        api_key_env="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    ),
    "groq": PresetSpec(
        name="groq",
        provider="groq",
        default_model="llama-3.3-70b-versatile",
        api_key_env="GROQ_API_KEY",
    ),
    "cerebras": PresetSpec(
        name="cerebras",
        provider="cerebras",
        default_model="llama-3.3-70b",
        api_key_env="CEREBRAS_API_KEY",
    ),
    "openrouter": PresetSpec(
        name="openrouter",
        provider="openrouter",
        default_model="google/gemini-2.5-flash",
        api_key_env="OPENROUTER_API_KEY",
    ),
    "cortensor-portal": PresetSpec(
        name="cortensor-portal",
        provider="openai",
        default_model="oss-20b",
        api_key_env="CORTENSOR_API_KEY",
        base_url="https://api.cortensor.app/v1",
        provider_identity={
            "model_family": "oss",
            "service_vendor": "cortensor",
            "transport_adapter": "openai_chat",
            "wire_protocol_family": "openai_chat_completions",
        },
    ),
    "cortensor-router": PresetSpec(
        name="cortensor-router",
        provider="cortensor",
        default_model="gpt-oss-20b",
        api_key_env="CORTENSOR_API_KEY",
        base_url=None,
    ),
    "offline-fake": PresetSpec(
        name="offline-fake",
        provider="openai",
        default_model="fake-model",
        api_key_env="OPENAI_API_KEY",
        base_url="http://127.0.0.1:8000/v1",
    ),
}


def default_base_config_path() -> Path:
    """Locate committed config/base.agents.json relative to the repository root."""
    candidate = Path(__file__).resolve().parents[2] / "config" / "base.agents.json"
    if candidate.is_file():
        return candidate
    return Path.cwd() / "config" / "base.agents.json"


def build_preset_config(
    preset_name: str,
    *,
    base_config: dict[str, Any],
    memory_enabled: bool,
    model_override: str | None = None,
    base_url_override: str | None = None,
    api_key_override: str | None = None,
) -> dict[str, Any]:
    """Produce an OpenMinion agents.json payload scoped to a single preset.

    Overrides are written strictly inside the agent's model_connections
    provider_config_overrides block so global providers.openai is never clobbered
    (avoiding openminion/openminion#1209).
    """
    if preset_name not in PRESETS:
        valid = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown preset {preset_name!r}. Valid presets: {valid}")

    spec = PRESETS[preset_name]
    cfg = copy.deepcopy(base_config)
    timeout_s = TURN_TIMEOUT_S[preset_name]
    model = model_override or spec.default_model

    cfg.setdefault("runtime", {})
    cfg["runtime"]["memory_enabled"] = bool(memory_enabled)
    cfg["runtime"]["chat_turn_timeout_seconds"] = timeout_s

    resolved_base_url = base_url_override or spec.base_url
    if preset_name == "cortensor-router" and not resolved_base_url:
        resolved_base_url = os.environ.get(
            "CORTENSOR_ROUTER_URL",
            "http://127.0.0.1:8080/api/v3/completions",
        )

    overrides: dict[str, Any] = {
        "model": model,
        "timeout_seconds": int(timeout_s),
    }
    if api_key_override is not None:
        overrides["api_key"] = api_key_override
    elif preset_name == "offline-fake":
        overrides["api_key"] = "offline-fake-key"
    else:
        overrides["api_key_env"] = spec.api_key_env

    if resolved_base_url:
        overrides["base_url"] = resolved_base_url
    if spec.provider_identity:
        overrides["provider_identity"] = dict(spec.provider_identity)

    agent_name = cfg.get("default_agent", "ledger")
    cfg.setdefault("agents", {})
    cfg["agents"][agent_name] = {
        "provider": spec.provider,
        "model": model,
        "provider_config_overrides": overrides,
        "model_connections": [
            {
                "id": f"pl-{preset_name}",
                "provider": spec.provider,
                "model": model,
                "provider_config_overrides": overrides,
            }
        ],
    }
    return cfg


def write_preset_config(
    preset_name: str,
    *,
    preset_root: Path,
    memory_enabled: bool,
    model_override: str | None = None,
    base_url_override: str | None = None,
    api_key_override: str | None = None,
    base_config_path: Path | None = None,
) -> Path:
    """Write a preset-scoped agents.json under .pl-data/<preset>/."""
    src_path = base_config_path or default_base_config_path()
    base_cfg = json.loads(src_path.read_text(encoding="utf-8"))
    cfg = build_preset_config(
        preset_name,
        base_config=base_cfg,
        memory_enabled=memory_enabled,
        model_override=model_override,
        base_url_override=base_url_override,
        api_key_override=api_key_override,
    )
    suffix = "recall" if memory_enabled else "extract"
    preset_root.mkdir(parents=True, exist_ok=True)
    out_path = preset_root / f"agents.{suffix}.json"
    out_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return out_path
