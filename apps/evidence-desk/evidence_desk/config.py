"""Provider configuration.

Two modes:

- ``echo`` (default): OpenMinion's credential-free provider. The full
  workflow runs and the deterministic grounding/duplicate logic is real,
  but no model is called, so verdict synthesis falls back to the
  deterministic draft and is labelled as such.
- ``openai-compatible``: any OpenAI-compatible endpoint (OpenAI, OpenRouter,
  DeepSeek, a local gateway, Cortensor Portal if you have access, ...).
  Set ``EVIDENCE_DESK_BASE_URL``, ``EVIDENCE_DESK_MODEL`` and put the key in
  ``EVIDENCE_DESK_API_KEY``. The generated config references the env var by
  name; the secret itself is never written to disk by this code.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

API_KEY_ENV = "EVIDENCE_DESK_API_KEY"


@dataclass
class ProviderSettings:
    mode: str  # "echo" | "openai-compatible"
    base_url: str | None = None
    model: str | None = None

    @property
    def is_real_model(self) -> bool:
        return self.mode != "echo"

    def describe(self) -> str:
        if not self.is_real_model:
            return "echo provider (no model call; deterministic fallback labelled)"
        return f"openai-compatible endpoint {self.base_url} model {self.model}"


def settings_from_env() -> ProviderSettings:
    base_url = os.environ.get("EVIDENCE_DESK_BASE_URL", "").strip()
    model = os.environ.get("EVIDENCE_DESK_MODEL", "").strip()
    if base_url and model:
        return ProviderSettings("openai-compatible", base_url, model)
    return ProviderSettings("echo")


def build_config(settings: ProviderSettings, state_db: str | Path) -> dict:
    if settings.is_real_model:
        return {
            "default_agent": "default",
            "agents": {
                "default": {"name": "default", "provider": "openai"}
            },
            "providers": {
                "openai": {
                    "model": settings.model,
                    "base_url": settings.base_url,
                    "api_key_env": API_KEY_ENV,
                    "max_tokens": 4096,
                    "timeout_seconds": 180,
                    "tool_call_strategy": "hybrid",
                }
            },
            "storage": {"backend": "sqlite", "path": str(state_db)},
        }
    return {
        "default_agent": "default",
        "agents": {"default": {"name": "default", "provider": "echo"}},
        "storage": {"backend": "sqlite", "path": str(state_db)},
    }


def write_config(settings: ProviderSettings, workdir: str | Path) -> Path:
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    config_path = workdir / "agents.json"
    config_path.write_text(
        json.dumps(build_config(settings, workdir / "openminion-state.db"), indent=2),
        encoding="utf-8",
    )
    return config_path
