"""Provider & environment configuration for MinionProbe's OpenMinion 0.1 runtime."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from dotenv import dotenv_values

ProviderName = Literal["openai", "ollama", "cortensor", "echo"]


@dataclass(frozen=True)
class ProbeProviderSettings:
    """Resolved model & provider configuration for MinionProbe."""

    provider: ProviderName
    model: str
    base_url: str
    api_key: str
    api_key_env: str
    timeout_seconds: int = 60
    cortensor_session_id: int = 1
    is_mock: bool = False


def load_provider_settings(
    *,
    env_file: str | Path | None = None,
    provider_override: str | None = None,
    model_override: str | None = None,
    base_url_override: str | None = None,
    api_key_override: str | None = None,
) -> ProbeProviderSettings:
    """Load provider settings from .env and process environment variables."""
    path = Path(env_file).expanduser() if env_file else Path.cwd() / ".env"
    if env_file is not None and not path.is_file():
        raise ValueError(f"Missing --env-file: {path}")
    env = {**{k: v for k, v in dotenv_values(path).items() if v is not None}, **os.environ}
    raw_provider = (provider_override or env.get("MINIONPROBE_PROVIDER") or "openai").strip().lower()
    if raw_provider not in {"openai", "ollama", "cortensor", "echo"}:
        raise ValueError(
            f"Unsupported provider {raw_provider!r}. Choose from: openai, ollama, cortensor, echo."
        )
    provider: ProviderName = raw_provider  # type: ignore[assignment]

    if provider == "openai":
        model = (
            model_override or env.get("MODEL_NAME") or env.get("OPENAI_MODEL") or "gpt-4.1-mini"
        ).strip()
        base_url = (
            base_url_override or env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).strip()
        api_key = (
            api_key_override if api_key_override is not None else env.get("OPENAI_API_KEY", "")
        ).strip()
        return ProbeProviderSettings(
            provider="openai",
            model=model,
            base_url=base_url,
            api_key=api_key,
            api_key_env="OPENAI_API_KEY",
            timeout_seconds=int(env.get("MINIONPROBE_TIMEOUT_SECONDS", "60")),
        )

    if provider == "ollama":
        model = (
            model_override or env.get("OLLAMA_MODEL") or env.get("MODEL_NAME") or "llama3.1"
        ).strip()
        base_url = (base_url_override or env.get("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").strip()
        api_key = (
            api_key_override if api_key_override is not None else env.get("OLLAMA_API_KEY", "")
        ).strip()
        return ProbeProviderSettings(
            provider="ollama",
            model=model,
            base_url=base_url,
            api_key=api_key,
            api_key_env="OLLAMA_API_KEY",
            timeout_seconds=int(env.get("MINIONPROBE_TIMEOUT_SECONDS", "90")),
        )

    if provider == "cortensor":
        model = (
            model_override or env.get("CORTENSOR_MODEL") or env.get("MODEL_NAME") or "gpt-oss-20b"
        ).strip()
        base_url = (
            base_url_override
            or env.get("CORTENSOR_BASE_URL")
            or "http://127.0.0.1:8080/api/v2/completions"
        ).strip()
        api_key = (
            api_key_override if api_key_override is not None else env.get("CORTENSOR_API_KEY", "")
        ).strip()
        session_id = int(env.get("CORTENSOR_SESSION_ID", "1"))
        return ProbeProviderSettings(
            provider="cortensor",
            model=model,
            base_url=base_url,
            api_key=api_key,
            api_key_env="CORTENSOR_API_KEY",
            timeout_seconds=int(env.get("MINIONPROBE_TIMEOUT_SECONDS", "420")),
            cortensor_session_id=session_id,
        )

    return ProbeProviderSettings(
        provider="echo",
        model="echo",
        base_url="",
        api_key="",
        api_key_env="",
        timeout_seconds=30,
    )


def write_openminion_runtime_config(
    *,
    home_root: Path,
    settings: ProbeProviderSettings,
    action_policy_mode: str = "ask",
    agent_name: str = "minionprobe",
) -> Path:
    """Write a clean, isolated OpenMinion 0.1 agents.json under home_root/.openminion/."""
    data_root = home_root / ".openminion"
    state_dir = data_root / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    config_path = data_root / "agents.json"

    providers_block: dict[str, Any] = {
        "openai": {
            "model": settings.model if settings.provider == "openai" else "gpt-4.1-mini",
            "api_key": settings.api_key if settings.provider == "openai" else "",
            "api_key_env": "OPENAI_API_KEY",
            "base_url": (
                settings.base_url if settings.provider == "openai" else "https://api.openai.com/v1"
            ),
            "timeout_seconds": settings.timeout_seconds,
            "temperature": 0.0,
            "tool_call_strategy": "native",
        },
        "ollama": {
            "model": settings.model if settings.provider == "ollama" else "llama3.1",
            "api_key": settings.api_key if settings.provider == "ollama" else "",
            "api_key_env": "OLLAMA_API_KEY",
            "base_url": (
                settings.base_url if settings.provider == "ollama" else "http://127.0.0.1:11434"
            ),
            "timeout_seconds": settings.timeout_seconds,
            "temperature": 0.0,
            "tool_call_strategy": "fallback",
        },
        "cortensor": {
            "model": settings.model if settings.provider == "cortensor" else "gpt-oss-20b",
            "api_key": settings.api_key if settings.provider == "cortensor" else "",
            "api_key_env": "CORTENSOR_API_KEY",
            "base_url": (
                settings.base_url
                if settings.provider == "cortensor"
                else "http://127.0.0.1:8080/api/v2/completions"
            ),
            "timeout_seconds": settings.timeout_seconds if settings.provider == "cortensor" else 420,
            "temperature": 0.1,
            "session_id": settings.cortensor_session_id,
            "tool_call_strategy": "hybrid",
        },
    }

    payload: dict[str, Any] = {
        "action_policy": {
            "mode": action_policy_mode,
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [],
        },
        "agents": {
            agent_name: {
                "name": agent_name,
                "default_channel": "console",
                "provider": settings.provider,
                "role": "diagnostic_agent",
                "system_prompt": (
                    "You are MinionProbe, an expert OpenMinion 0.1 diagnostic and "
                    "regression-testing agent. Use read-only inspection tools first and "
                    "only invoke write tools when explicitly asked to patch or generate "
                    "a repro script."
                ),
            }
        },
        "enabled_channels": ["console"],
        "gateway": {
            "host": "127.0.0.1",
            "port": 18789,
            "api_turn_timeout_seconds": max(settings.timeout_seconds, 45),
        },
        "providers": providers_block,
        "runtime": {
            "daemon_auto_start": False,
            "process_mode": "embedded",
            "demo_mode": settings.provider == "echo",
            "memory_enabled": False,
            "telemetry_enabled": False,
            "provider_retry_max_attempts": 1 if settings.is_mock else 2,
            "agent_loop_max_steps": 12,
            "tool_selection": {
                "mode": "typed",
                "schema_exposure": "full",
                "max_tools_per_turn": 8,
            },
        },
        "self_improvement": {
            "enabled": False,
        },
        "storage": {
            "backend": "sqlite",
            "path": str(state_dir / "openminion.db"),
        },
    }

    # Runtime directories are private; restrict the credential-bearing file too.
    with os.fdopen(
        os.open(config_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8"
    ) as out:
        json.dump(payload, out, indent=2)
    return config_path
