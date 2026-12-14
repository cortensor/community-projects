"""OpenMinion 0.1 provider presets and isolated agents.json builder."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    agent_id: str
    runtime_provider: str
    default_model: str
    default_base_url: str
    api_key_env: str
    timeout_seconds: int = 90
    requires_key: bool = True


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "cortensor-portal": ProviderSpec(
        name="cortensor-portal",
        agent_id="triage-cortensor-portal",
        runtime_provider="openai",
        default_model="oss-20b",
        default_base_url="https://api.cortensor.app/v1",
        api_key_env="CORTENSOR_API_KEY",
        timeout_seconds=480,
    ),
    "cortensor-router": ProviderSpec(
        name="cortensor-router",
        agent_id="triage-cortensor-router",
        runtime_provider="cortensor",
        default_model="gpt-oss-20b",
        default_base_url="http://127.0.0.1:8080/api/v2/completions",
        api_key_env="CORTENSOR_API_KEY",
        timeout_seconds=420,
        requires_key=False,
    ),
    "gemini": ProviderSpec(
        name="gemini",
        agent_id="triage-gemini",
        runtime_provider="openai",
        default_model="gemini-3.5-flash-lite",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key_env="GEMINI_API_KEY",
        timeout_seconds=90,
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        agent_id="triage-openrouter",
        runtime_provider="openrouter",
        default_model="openai/gpt-4.1-mini",
        default_base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        timeout_seconds=90,
    ),
    "openai": ProviderSpec(
        name="openai",
        agent_id="triage-openai",
        runtime_provider="openai",
        default_model="gpt-4.1-mini",
        default_base_url="https://api.openai.com/v1",
        api_key_env="OPENAI_API_KEY",
        timeout_seconds=90,
    ),
    "ollama": ProviderSpec(
        name="ollama",
        agent_id="triage-ollama",
        runtime_provider="ollama",
        default_model="llama3.1",
        default_base_url="http://127.0.0.1:11434",
        api_key_env="",
        timeout_seconds=120,
        requires_key=False,
    ),
    "local-replay": ProviderSpec(
        name="local-replay",
        agent_id="triage-local-replay",
        runtime_provider="openai",
        default_model="minion-triage-replay-v1",
        default_base_url="http://127.0.0.1:0/v1",
        api_key_env="",
        timeout_seconds=30,
        requires_key=False,
    ),
}


_PLACEHOLDER_PREFIXES = ("your-", "your_", "replace-", "changeme", "sk-your", "<")
_PLACEHOLDER_MARKERS = ("placeholder", "example", "here", "dummy", "fake")


def has_real_api_key(env_var: str) -> bool:
    """Return True only when ``env_var`` holds a non-empty, non-placeholder credential."""
    if not env_var:
        return False
    value = os.environ.get(env_var, "").strip()
    if not value or len(value) < 8:
        return False
    lowered = value.lower()
    if any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return False
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        return False
    return True


def resolve_provider_spec(provider: str) -> ProviderSpec:
    normalized = (provider or "").strip().lower()
    if normalized == "auto":
        if has_real_api_key("CORTENSOR_API_KEY"):
            normalized = "cortensor-portal"
        elif has_real_api_key("GEMINI_API_KEY"):
            normalized = "gemini"
        elif has_real_api_key("OPENROUTER_API_KEY"):
            normalized = "openrouter"
        elif has_real_api_key("OPENAI_API_KEY"):
            normalized = "openai"
        else:
            normalized = "local-replay"
    if normalized not in PROVIDER_SPECS:
        supported = ", ".join(sorted(PROVIDER_SPECS))
        raise ValueError(
            f"Unknown provider {provider!r}. Supported providers: auto, {supported}"
        )
    return PROVIDER_SPECS[normalized]


def write_isolated_agents_config(
    *,
    runtime_root: Path,
    spec: ProviderSpec,
    model: str | None = None,
    base_url: str | None = None,
    api_key_override: str | None = None,
) -> tuple[Path, Path, Path, str]:
    """Write a clean, isolated OpenMinion agents.json under ``runtime_root``.

    Returns ``(config_path, home_root, data_root, resolved_model)``.
    """
    home_root = (runtime_root / "home").resolve()
    data_root = (runtime_root / "data").resolve()
    home_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)

    resolved_model = (model or spec.default_model).strip()
    resolved_base_url = (base_url or spec.default_base_url).strip()

    provider_override: dict[str, Any] = {
        "model": resolved_model,
        "base_url": resolved_base_url,
        "timeout_seconds": spec.timeout_seconds,
        "temperature": 0.1,
    }
    if spec.api_key_env:
        provider_override["api_key_env"] = spec.api_key_env
    if api_key_override:
        provider_override["api_key"] = api_key_override

    providers_block: dict[str, Any] = {
        spec.runtime_provider: dict(provider_override),
    }

    payload: dict[str, Any] = {
        "default_agent": spec.agent_id,
        "providers": providers_block,
        "agents": {
            spec.agent_id: {
                "name": spec.agent_id,
                "role": f"MinionTriage ({spec.name})",
                "default_channel": "console",
                "provider": spec.runtime_provider,
                "provider_config_overrides": dict(provider_override),
            }
        },
    }

    config_path = (home_root / "agents.json").resolve()
    config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return config_path, home_root, data_root, resolved_model
