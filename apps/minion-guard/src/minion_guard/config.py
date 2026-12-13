"""Configuration builders wiring environment credentials into OpenMinion 0.1.26."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from openminion import OpenMinionConfig
from openminion.base.config import AgentProfileConfig

ProviderName = Literal["anthropic", "openai", "cortensor"]


@dataclass(frozen=True)
class GuardProviderSettings:
    """Resolved runtime provider settings without exposing credential values."""

    provider: ProviderName
    model: str
    base_url: str
    api_key_env: str
    has_credentials: bool
    cortensor_session_id: int = 1

    def to_safe_dict(self) -> dict[str, object]:
        """Return a redacted summary safe for trace artifacts and CLI output."""
        parsed = urlparse(self.base_url)
        host = parsed.netloc or self.base_url
        return {
            "provider": self.provider,
            "model": self.model,
            "endpoint_host": host,
            "api_key_env": self.api_key_env,
            "has_credentials": self.has_credentials,
            "cortensor_session_id": self.cortensor_session_id if self.provider == "cortensor" else None,
        }


def resolve_provider_settings(
    provider: str | None = None,
    *,
    model: str | None = None,
    base_url: str | None = None,
) -> GuardProviderSettings:
    """Resolve active LLM provider parameters from arguments and environment variables."""
    chosen = (provider or os.environ.get("MINION_GUARD_PROVIDER") or "anthropic").strip().lower()
    if chosen not in {"anthropic", "openai", "cortensor"}:
        raise ValueError(f"Unsupported provider {chosen!r}; expected anthropic, openai, or cortensor.")

    if chosen == "anthropic":
        env_name = "ANTHROPIC_API_KEY"
        resolved_model = (model or os.environ.get("MINION_GUARD_MODEL") or "claude-opus-4-6").strip()
        resolved_base = (
            base_url or os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com/v1"
        ).strip().rstrip("/")
        return GuardProviderSettings(
            provider="anthropic",
            model=resolved_model,
            base_url=resolved_base,
            api_key_env=env_name,
            has_credentials=bool(os.environ.get(env_name, "").strip()),
        )

    if chosen == "openai":
        env_name = "OPENAI_API_KEY"
        resolved_model = (model or os.environ.get("MINION_GUARD_MODEL") or "gpt-4.1-mini").strip()
        resolved_base = (
            base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).strip().rstrip("/")
        return GuardProviderSettings(
            provider="openai",
            model=resolved_model,
            base_url=resolved_base,
            api_key_env=env_name,
            has_credentials=bool(os.environ.get(env_name, "").strip()),
        )

    raw_sid = (os.environ.get("CORTENSOR_SESSION_ID") or "1").strip()
    try:
        sid = int(raw_sid)
    except ValueError as exc:
        raise ValueError(f"Invalid CORTENSOR_SESSION_ID={raw_sid!r}: expected integer.") from exc

    resolved_model = (model or os.environ.get("CORTENSOR_MODEL") or "gpt-oss-20b").strip()
    resolved_base = (
        base_url
        or os.environ.get("CORTENSOR_ROUTER_URL")
        or "http://127.0.0.1:8080/api/v2/completions"
    ).strip().rstrip("/")
    return GuardProviderSettings(
        provider="cortensor",
        model=resolved_model,
        base_url=resolved_base,
        api_key_env="CORTENSOR_API_KEY",
        has_credentials=bool(os.environ.get("CORTENSOR_API_KEY", "").strip()),
        cortensor_session_id=sid,
    )


def build_openminion_config(
    *,
    storage_root: Path,
    settings: GuardProviderSettings,
    agent_name: str = "minion-guard",
    skills_dir: Path | None = None,
) -> OpenMinionConfig:
    """Build an isolated ``OpenMinionConfig`` with explicit ``agents`` catalog entries."""
    cfg = OpenMinionConfig()
    cfg.storage.root_dir = str(storage_root)

    if settings.provider == "anthropic":
        cfg.providers.anthropic.model = settings.model
        cfg.providers.anthropic.base_url = settings.base_url
        cfg.providers.anthropic.api_key_env = settings.api_key_env
        cfg.providers.anthropic.max_tokens = 2048
        cfg.providers.anthropic.tool_call_strategy = "native"
    elif settings.provider == "openai":
        cfg.providers.openai.model = settings.model
        cfg.providers.openai.base_url = settings.base_url
        cfg.providers.openai.api_key_env = settings.api_key_env
        cfg.providers.openai.tool_call_strategy = "hybrid"
    else:
        cfg.providers.cortensor.model = settings.model
        cfg.providers.cortensor.base_url = settings.base_url
        cfg.providers.cortensor.api_key_env = settings.api_key_env
        cfg.providers.cortensor.session_id = settings.cortensor_session_id
        cfg.providers.cortensor.tool_call_strategy = "fallback"

    skills = [str(skills_dir)] if skills_dir and skills_dir.exists() else []
    cfg.agents = {
        agent_name: AgentProfileConfig(
            name=agent_name,
            role="Cortensor and OpenMinion Workspace Auditor",
            provider=settings.provider,
            skill_catalog=skills,
        )
    }
    cfg.default_agent = agent_name
    return cfg
