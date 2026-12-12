"""Provider config builders for Cortensor Portal/Router, Gemini, OpenAI, Ollama, and echo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def build_agents_config(
    *,
    provider: str = "cortensor-portal",
    model: str | None = None,
    base_url: str | None = None,
    api_key_env: str | None = None,
    timeout_seconds: int | None = None,
    cortensor_session_id: int = 1,
    storage_path: str | Path | None = None,
    single_process: bool = True,
) -> dict[str, Any]:
    """Generate an OpenMinion 0.1.26 agents.json payload for the requested preset."""
    preset = (provider or "cortensor-portal").strip().lower()
    runtime_section: dict[str, Any] = {
        "process_mode": "single-process" if single_process else "auto",
        "daemon_auto_start": False,
    }
    policy_section: dict[str, Any] = {
        "mode": "enforce_safe",
        "rules": [
            {
                "match": {"tool_name": "write_remediation_report"},
                "mode": "ask",
            }
        ],
    }

    def _finalize(payload: dict[str, Any]) -> dict[str, Any]:
        payload["runtime"] = dict(runtime_section)
        payload["action_policy"] = dict(policy_section)
        if storage_path is not None:
            payload["storage"] = {"path": str(Path(storage_path).expanduser().resolve())}
        return payload

    if preset == "echo":
        return _finalize({
            "default_agent": "default",
            "agents": {
                "default": {
                    "provider": "echo",
                }
            },
            "providers": {
                "echo": {
                    "model": model or "echo",
                }
            },
        })

    if preset == "cortensor-portal":
        effective_model = model or "oss-20b"
        return _finalize({
            "default_agent": "default",
            "agents": {
                "default": {
                    "provider": "openai",
                }
            },
            "providers": {
                "openai": {
                    "model": effective_model,
                    "base_url": base_url or "https://api.cortensor.app/v1",
                    "api_key_env": api_key_env or "CORTENSOR_API_KEY",
                    "timeout_seconds": timeout_seconds or 480,
                    "temperature": 0.1,
                    "tool_call_strategy": "hybrid",
                    "provider_identity": {
                        "transport_adapter": "openai_chat",
                        "wire_protocol_family": "openai_chat_completions",
                        "service_vendor": "cortensor",
                    },
                }
            },
        })

    if preset == "cortensor-router":
        effective_model = model or "gpt-oss-20b"
        return _finalize({
            "default_agent": "default",
            "agents": {
                "default": {
                    "provider": "cortensor",
                }
            },
            "providers": {
                "cortensor": {
                    "model": effective_model,
                    "base_url": base_url or "http://127.0.0.1:8080/api/v2/completions",
                    "api_key_env": api_key_env or "CORTENSOR_API_KEY",
                    "timeout_seconds": timeout_seconds or 420,
                    "session_id": cortensor_session_id,
                    "api_mode": "auto",
                    "tool_call_strategy": "hybrid",
                }
            },
        })

    if preset == "ollama":
        return _finalize({
            "default_agent": "default",
            "agents": {
                "default": {
                    "provider": "ollama",
                }
            },
            "providers": {
                "ollama": {
                    "model": model or "llama3.1",
                    "base_url": base_url or "http://127.0.0.1:11434",
                    "timeout_seconds": timeout_seconds or 300,
                    "temperature": 0.1,
                    "tool_call_strategy": "hybrid",
                }
            },
        })

    openai_compat_presets: dict[str, tuple[str, str, str]] = {
        "openai": ("gpt-4.1-mini", "https://api.openai.com/v1", "OPENAI_API_KEY"),
        "gemini": (
            "gemini-3.6-flash",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            "GEMINI_API_KEY",
        ),
        "openrouter": (
            "openai/gpt-4.1-mini",
            "https://openrouter.ai/api/v1",
            "OPENROUTER_API_KEY",
        ),
        "groq": (
            "llama-3.3-70b-versatile",
            "https://api.groq.com/openai/v1",
            "GROQ_API_KEY",
        ),
    }
    if preset in openai_compat_presets:
        default_model, default_url, default_env = openai_compat_presets[preset]
        provider_key = "openrouter" if preset == "openrouter" else (
            "groq" if preset == "groq" else "openai"
        )
        provider_block: dict[str, Any] = {
            "model": model or default_model,
            "base_url": base_url or default_url,
            "api_key_env": api_key_env or default_env,
            "timeout_seconds": timeout_seconds or 120,
            "temperature": 0.1,
            "tool_call_strategy": "hybrid",
        }
        if preset == "gemini":
            provider_block["provider_identity"] = {
                "transport_adapter": "openai_chat",
                "wire_protocol_family": "openai_chat_completions",
                "service_vendor": "gemini",
            }
        return _finalize({
            "default_agent": "default",
            "agents": {
                "default": {
                    "provider": provider_key,
                }
            },
            "providers": {
                provider_key: provider_block,
            },
        })

    raise ValueError(f"Unsupported provider preset: {provider!r}")


def write_agents_config(
    config_path: Path,
    *,
    provider: str = "cortensor-portal",
    model: str | None = None,
    base_url: str | None = None,
    api_key_env: str | None = None,
    timeout_seconds: int | None = None,
    cortensor_session_id: int = 1,
    storage_path: str | Path | None = None,
    single_process: bool = True,
) -> Path:
    """Write an agents.json configuration file and return its resolved path."""
    resolved = config_path.expanduser().resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    payload = build_agents_config(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
        timeout_seconds=timeout_seconds,
        cortensor_session_id=cortensor_session_id,
        storage_path=storage_path,
        single_process=single_process,
    )
    resolved.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return resolved
