"""Post-CSC OpenMinionConfig builders for Cortensor, Pollinations (zero-key), OpenAI, OpenRouter, Ollama, and Echo."""

from __future__ import annotations

import os
from typing import Literal

from openminion import OpenMinionConfig
from openminion.base.config.core import AgentProfileConfig
from openminion.base.config.providers import (
    CortensorProviderConfig,
    OllamaProviderConfig,
    OpenAIProviderConfig,
    OpenRouterProviderConfig,
    ProvidersConfig,
)

ProviderMode = Literal["auto", "cortensor", "pollinations", "openai", "openrouter", "ollama", "echo"]


def resolve_provider_mode(requested: ProviderMode = "auto") -> str:
    if requested != "auto":
        return requested
    if os.environ.get("CORTENSOR_API_KEY") or os.environ.get("CORTENSOR_BASE_URL"):
        return "cortensor"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_BASE_URL"):
        return "ollama"
    return "pollinations"


def build_openminion_config(
    mode: ProviderMode = "auto",
    *,
    model_override: str | None = None,
    base_url_override: str | None = None,
) -> tuple[OpenMinionConfig, str, str]:
    """Construct a valid post-CSC OpenMinionConfig with coordinator & specialist agent profiles.

    Returns ``(config, resolved_mode, resolved_model)``.
    """
    resolved = resolve_provider_mode(mode)

    if resolved == "cortensor":
        model = model_override or os.environ.get("CORTENSOR_MODEL", "gpt-oss-20b")
        base_url = base_url_override or os.environ.get(
            "CORTENSOR_BASE_URL", "http://127.0.0.1:5010/api/v2/completions"
        )
        provider_key = "cortensor"
        providers = ProvidersConfig(
            cortensor=CortensorProviderConfig(
                model=model,
                base_url=base_url,
                api_key=os.environ.get("CORTENSOR_API_KEY", ""),
                tool_call_strategy="hybrid",
            )
        )
    elif resolved == "openai":
        model = model_override or os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
        base_url = base_url_override or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        provider_key = "openai"
        providers = ProvidersConfig(
            openai=OpenAIProviderConfig(
                model=model,
                base_url=base_url,
                api_key=os.environ.get("OPENAI_API_KEY", ""),
                tool_call_strategy="hybrid",
            )
        )
    elif resolved == "openrouter":
        model = model_override or os.environ.get("OPENROUTER_MODEL", "openai/gpt-4.1-mini")
        base_url = base_url_override or "https://openrouter.ai/api/v1"
        provider_key = "openrouter"
        providers = ProvidersConfig(
            openrouter=OpenRouterProviderConfig(
                model=model,
                base_url=base_url,
                api_key=os.environ.get("OPENROUTER_API_KEY", ""),
                app_name="router-sentinel",
                tool_call_strategy="hybrid",
            )
        )
    elif resolved == "ollama":
        model = model_override or os.environ.get("OLLAMA_MODEL", "llama3.1")
        base_url = base_url_override or os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        provider_key = "ollama"
        providers = ProvidersConfig(
            ollama=OllamaProviderConfig(
                model=model,
                base_url=base_url,
                tool_call_strategy="fallback",
            )
        )
    elif resolved == "echo":
        model = model_override or "echo"
        provider_key = "echo"
        providers = ProvidersConfig()
    else:
        # Zero-key real model-backed OpenAI-compatible fallback (Pollinations)
        resolved = "pollinations"
        model = model_override or os.environ.get("POLLINATIONS_MODEL", "openai")
        base_url = base_url_override or "https://text.pollinations.ai/openai"
        provider_key = "openai"
        providers = ProvidersConfig(
            openai=OpenAIProviderConfig(
                model=model,
                base_url=base_url,
                api_key=os.environ.get("POLLINATIONS_API_KEY", "pollinations-public-free"),
                tool_call_strategy="native",
                timeout_seconds=240,
            )
        )

    cfg = OpenMinionConfig(
        default_agent="coordinator",
        agents={
            "coordinator": AgentProfileConfig(
                name="coordinator",
                role="Cortensor endpoint & MCP audit coordinator",
                provider=provider_key,
                tool_schema_shortlisting_enabled=True,
                has_tool_schema_shortlisting_enabled=True,
            ),
            "mcp_specialist": AgentProfileConfig(
                name="mcp_specialist",
                role="Bounded Remote MCP & security verification subagent",
                provider=provider_key,
                tool_schema_shortlisting_enabled=True,
                has_tool_schema_shortlisting_enabled=True,
            ),
        },
        providers=providers,
    )
    return cfg, resolved, model
