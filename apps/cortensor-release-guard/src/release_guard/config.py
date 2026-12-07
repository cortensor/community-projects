"""Config builder for OpenMinion 0.1.25 supporting echo, local Ollama, and Cortensor Portal/Router."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Literal

from openminion.base.config import OpenMinionConfig

ProviderName = Literal["echo", "ollama", "cortensor-portal", "cortensor-router"]

DEFAULT_MODELS: dict[ProviderName, str] = {
    "echo": "echo",
    "ollama": "qwen3:8b",
    "cortensor-portal": "oss-20b",
    "cortensor-router": "gpt-oss-20b",
}


def resolve_default_model(provider: ProviderName, model: str | None = None) -> str:
    return model or DEFAULT_MODELS[provider]


def build_runtime_config(
    *,
    home_root: Path,
    provider: ProviderName = "ollama",
    model: str | None = None,
    base_url: str | None = None,
    ollama_tool_strategy: Literal["native", "fallback"] = "native",
) -> Path:
    """Materialize a minimal secret-free OpenMinion ``agents.json`` under ``home_root/.openminion``."""
    cfg_dir = home_root / ".openminion"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = cfg_dir / "agents.json"

    cfg = copy.deepcopy(OpenMinionConfig().to_dict(persistence=True))

    providers = cfg.setdefault("providers", {})
    resolved_model = resolve_default_model(provider, model)
    if provider == "ollama":
        ollama_cfg = providers.setdefault("ollama", {})
        ollama_cfg["base_url"] = base_url or ollama_cfg.get("base_url") or "http://127.0.0.1:11434"
        ollama_cfg["model"] = resolved_model
        ollama_cfg["timeout_seconds"] = 90
        ollama_cfg["tool_call_strategy"] = ollama_tool_strategy
        active_provider = "ollama"
    elif provider == "cortensor-portal":
        openai_cfg = providers.setdefault("openai", {})
        openai_cfg["base_url"] = base_url or "https://api.cortensor.app/v1"
        openai_cfg["api_key"] = ""
        openai_cfg["api_key_env"] = "CORTENSOR_API_KEY"
        openai_cfg["model"] = resolved_model
        openai_cfg["timeout_seconds"] = 120
        active_provider = "openai"
    elif provider == "cortensor-router":
        cort_cfg = providers.setdefault("cortensor", {})
        cort_cfg["base_url"] = base_url or "http://127.0.0.1:8080/api/v2/completions"
        cort_cfg["api_key"] = ""
        cort_cfg["api_key_env"] = "CORTENSOR_API_KEY"
        cort_cfg["model"] = resolved_model
        active_provider = "cortensor"
    else:
        active_provider = "echo"

    cfg.setdefault("agents", {}).setdefault("openminion", {}).update(
        {
            "default_channel": "console",
            "name": "openminion",
            "provider": active_provider,
        }
    )
    runtime_cfg = cfg.setdefault("runtime", {})
    runtime_cfg["daemon_auto_start"] = False
    runtime_cfg["process_mode"] = "embedded"
    runtime_cfg["agent_loop_max_steps"] = 12
    runtime_cfg["brain_turn_timeout_seconds"] = 120

    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg_path
