"""Configuration helpers for cortensor-router-auditor."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from openminion.base.config import OpenMinionConfig

ProviderMode = Literal["echo", "openai", "cortensor"]


@dataclass(frozen=True)
class AuditorSettings:
    provider_mode: ProviderMode = "echo"
    model: str = "deepseek-chat"
    base_url: str = "https://api.deepseek.com/v1"
    api_key_env: str = "OPENAI_API_KEY"
    cortensor_api_url: str = "http://127.0.0.1:8080/api/v2/completions"
    cortensor_session_id: int = 1
    proxy_url: str | None = None

    def describe(self) -> str:
        if self.provider_mode == "echo":
            return "echo (zero-key deterministic mode)"
        if self.provider_mode == "cortensor":
            return f"cortensor ({self.cortensor_api_url}, session={self.cortensor_session_id}, model={self.model})"
        return f"openai-compatible ({self.base_url}, model={self.model})"


def load_dotenv_secrets_into_env(env_path: Path) -> bool:
    """Load non-empty KEY=VALUE entries from env.local into process env without echoing."""
    if not env_path.exists():
        return False
    loaded = False
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v and k not in os.environ:
            os.environ[k] = v
            loaded = True
    # Map DeepSeek settings to OpenAI-compatible env vars when OPENAI_API_KEY is unset
    if os.environ.get("DEEPSEEK_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = os.environ["DEEPSEEK_API_KEY"]
    return loaded


def settings_from_env(provider_override: ProviderMode | None = None) -> AuditorSettings:
    """Resolve runtime provider settings from environment variables."""
    mode_raw = (provider_override or os.environ.get("AUDITOR_PROVIDER") or "").strip().lower()
    if mode_raw not in ("echo", "openai", "cortensor"):
        if os.environ.get("CORTENSOR_API_URL") and os.environ.get("CORTENSOR_API_KEY"):
            mode_raw = "cortensor"
        elif os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY"):
            mode_raw = "openai"
        else:
            mode_raw = "echo"

    base_url = (
        os.environ.get("AUDITOR_BASE_URL")
        or os.environ.get("DEEPSEEK_BASE_URL")
        or "https://api.openai.com/v1"
    ).strip()
    if base_url == "https://api.deepseek.com":
        base_url = "https://api.deepseek.com/v1"

    model = (
        os.environ.get("AUDITOR_MODEL")
        or os.environ.get("DEEPSEEK_MODEL")
        or ("gpt-oss-20b" if mode_raw == "cortensor" else "deepseek-chat")
    ).strip()

    cortensor_url = os.environ.get("CORTENSOR_API_URL", "http://127.0.0.1:8080/api/v2/completions").strip()
    session_id = int(os.environ.get("CORTENSOR_SESSION_ID", "1") or "1")
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or None

    return AuditorSettings(
        provider_mode=mode_raw,  # type: ignore[arg-type]
        model=model,
        base_url=base_url,
        api_key_env="CORTENSOR_API_KEY" if mode_raw == "cortensor" else "OPENAI_API_KEY",
        cortensor_api_url=cortensor_url,
        cortensor_session_id=session_id,
        proxy_url=proxy,
    )


def build_openminion_config(settings: AuditorSettings) -> OpenMinionConfig:
    """Construct an in-memory OpenMinionConfig tailored to the selected provider mode."""
    agent_provider = settings.provider_mode
    payload: dict[str, object] = {
        "default_agent": "auditor",
        "agents": {
            "auditor": {
                "name": "auditor",
                "provider": agent_provider,
                "structural_tool_results": True,
            }
        },
        "providers": {
            "openai": {
                "base_url": settings.base_url,
                "model": settings.model,
                "api_key_env": "OPENAI_API_KEY",
                "timeout_seconds": 45,
                "temperature": 0.1,
                "tool_call_strategy": "native",
            },
            "cortensor": {
                "base_url": settings.cortensor_api_url,
                "model": settings.model,
                "api_key_env": "CORTENSOR_API_KEY",
                "session_id": settings.cortensor_session_id,
                "timeout_seconds": 90,
                "tool_call_strategy": "hybrid",
            },
        },
    }
    return OpenMinionConfig.from_dict(payload)
