"""Provider profile configuration builder for OpenMinion agents.json."""

from __future__ import annotations

import json
import os
from pathlib import Path

from openminion import OpenMinionConfig
from openminion.base.config import AgentProfileConfig
from pydantic import BaseModel


class ProviderSpec(BaseModel):
    """Normalized model provider target without storing raw API keys."""

    provider: str
    sdk_provider: str
    model: str
    api_key_env: str
    base_url: str
    agent_id: str = "drift_coordinator"


_PROVIDER_DEFAULTS: dict[str, tuple[str, str, str, str]] = {
    "gemini": (
        "openai",
        "gemini-2.5-flash",
        "GEMINI_API_KEY",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
    ),
    "openai": ("openai", "gpt-4.1-mini", "OPENAI_API_KEY", "https://api.openai.com/v1"),
    "openrouter": (
        "openrouter",
        "openai/gpt-4.1-mini",
        "OPENROUTER_API_KEY",
        "https://openrouter.ai/api/v1",
    ),
    "anthropic": (
        "anthropic",
        "claude-sonnet-5",
        "ANTHROPIC_API_KEY",
        "https://api.anthropic.com/v1",
    ),
    "groq": (
        "groq",
        "llama-3.3-70b-versatile",
        "GROQ_API_KEY",
        "https://api.groq.com/openai/v1",
    ),
    "ollama": ("ollama", "qwen2.5:3b", "OLLAMA_API_KEY", "http://127.0.0.1:11434"),
    "cortensor": (
        "cortensor",
        "gpt-oss-20b",
        "CORTENSOR_API_KEY",
        "http://127.0.0.1:8080/api/v2/completions",
    ),
}


def load_local_dotenv(start_dir: str | Path | None = None) -> None:
    """Load key=value pairs from .env without overwriting existing env vars."""
    base = Path(start_dir).resolve() if start_dir else Path(__file__).resolve().parents[3]
    for candidate in (base / ".env", Path.cwd() / ".env"):
        if not candidate.is_file():
            continue
        for raw_line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k_clean = k.strip()
            v_clean = v.strip().strip("\"'")
            if k_clean and v_clean:
                os.environ.setdefault(k_clean, v_clean)
        break


def resolve_provider_spec(provider: str, model: str | None = None) -> ProviderSpec:
    """Resolve provider defaults, preserving OPENAI_BASE_URL and Portal env overrides."""
    key = provider.strip().lower() or "gemini"
    if key not in _PROVIDER_DEFAULTS:
        supported = ", ".join(sorted(_PROVIDER_DEFAULTS))
        raise ValueError(f"Unsupported provider {provider!r}; expected one of: {supported}")

    sdk_provider, default_model, api_key_env, default_url = _PROVIDER_DEFAULTS[key]
    base_url = default_url
    if key == "openai":
        custom_openai_url = os.environ.get("OPENAI_BASE_URL", "").strip()
        if custom_openai_url:
            base_url = custom_openai_url
    elif key == "cortensor":
        portal_url = os.environ.get("CORTENSOR_PORTAL_URL", "").strip()
        if portal_url:
            base_url = portal_url
        if not os.environ.get("CORTENSOR_API_KEY") and os.environ.get("CORTENSOR_PORTAL_API_KEY"):
            api_key_env = "CORTENSOR_PORTAL_API_KEY"

    return ProviderSpec(
        provider=key,
        sdk_provider=sdk_provider,
        model=(model or default_model).strip(),
        api_key_env=api_key_env,
        base_url=base_url,
    )


def write_agent_profile_config(spec: ProviderSpec, dest_path: str | Path) -> Path:
    """Write a clean OpenMinion config JSON referencing env var secrets only."""
    cfg = OpenMinionConfig()
    profile = AgentProfileConfig(
        name=spec.agent_id,
        role="Documentation-to-code drift auditor",
        provider=spec.sdk_provider,
        system_prompt="Audit documentation against ground-truth verification evidence.",
    )
    cfg.agents[spec.agent_id] = profile
    cfg.default_agent = spec.agent_id
    cfg.agents["patch_drafter"] = AgentProfileConfig(
        name="patch_drafter",
        role="Policy-gated unified diff proposal author",
        provider=spec.sdk_provider,
        system_prompt="Draft minimal unified diffs under .driftguard/patches/ only when approved.",
    )

    payload = cfg.to_dict()
    provider_block = payload.setdefault("providers", {}).setdefault(spec.sdk_provider, {})
    provider_block["model"] = spec.model
    provider_block["api_key"] = ""
    provider_block["api_key_env"] = spec.api_key_env
    provider_block["base_url"] = spec.base_url
    if spec.sdk_provider == "ollama":
        provider_block["timeout_seconds"] = 240
        payload.setdefault("gateway", {})["api_turn_timeout_seconds"] = 240

    out_path = Path(dest_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path
