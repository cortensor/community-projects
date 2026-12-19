"""Choose Replay Mode or a live OpenMinion provider. Never log key material."""

from __future__ import annotations

import os
from typing import Mapping

# Defaults below come from the hackathon notes and `openminion setup --list-providers`.
# This environment had no provider API key, so none of these model ids were called.
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-20b",
    "openrouter": "google/gemma-4-26b-a4b-it:free",
    "cortensor": "oss-20b",
    "cortensor-portal": "oss-20b",
}

_KEY_FOR = {
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "cortensor": "CORTENSOR_API_KEY",
    "cortensor-portal": "CORTENSOR_API_KEY",
}

# Auto-pick order when a key is present and DRYUNDO_PROVIDER is empty.
_AUTO = ("groq", "openrouter", "cortensor-portal")


def detect_mode(env: Mapping[str, str] | None = None) -> dict[str, object]:
    source = env if env is not None else os.environ
    requested = str(source.get("DRYUNDO_PROVIDER") or "").strip().lower()
    forced = str(source.get("DRYUNDO_FORCE_REPLAY") or "").strip() == "1"
    model_override = str(source.get("DRYUNDO_MODEL") or "").strip() or None

    def replay(reason: str | None = None, key_env: str | None = None) -> dict[str, object]:
        payload: dict[str, object] = {
            "mode": "replay",
            "provider": "echo",
            "runtime_provider": "echo",
            "model": None,
            "live_ready": False,
            "key_env": key_env,
        }
        if reason:
            payload["reason"] = reason
        return payload

    def live(provider: str) -> dict[str, object]:
        runtime = "cortensor" if provider == "cortensor-portal" else provider
        return {
            "mode": "live",
            "provider": provider,
            "runtime_provider": runtime,
            "model": model_override or DEFAULT_MODELS.get(provider),
            "live_ready": True,
            "key_env": _KEY_FOR[provider],
        }

    if forced or requested in {"echo", "replay"}:
        return replay()

    if requested in _KEY_FOR:
        key_name = _KEY_FOR[requested]
        if source.get(key_name):
            return live(requested)
        return replay(f"{key_name} is not set", key_name)

    if requested:
        return replay(f"Unknown provider {requested}")

    for provider in _AUTO:
        if source.get(_KEY_FOR[provider]):
            return live(provider)
    return replay()
