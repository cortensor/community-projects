"""Provider routes and OpenMinion config generation.

A route is one way to reach a model through the OpenMinion SDK. The
app writes a minimal agents.json per route and passes it to
Agent(config_path=...). Secrets are never written into the config:
keyed routes name the environment variable the SDK should read.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Route:
    id: str
    label: str
    provider: str          # agents.<id>.provider value
    model: str
    base_url: str = ""
    api_key_env: str = ""
    needs_key: bool = False
    note: str = ""


ROUTES: dict[str, Route] = {r.id: r for r in [
    Route(
        id="ollama", label="Local model (Ollama)", provider="ollama",
        model=os.environ.get("LEDGER_OLLAMA_MODEL", "qwen2.5:1.5b"),
        base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        note="No key, no account. Runs on this machine. The demo route.",
    ),
    Route(
        id="cortensor-portal", label="Cortensor Portal", provider="openai",
        model="oss-20b", base_url="https://api.cortensor.app/v1",
        api_key_env="CORTENSOR_API_KEY", needs_key=True,
        note="Hosted Cortensor inference. Optional for qualification, "
             "access is coordinated with the hackathon team.",
    ),
    Route(
        id="cortensor-router", label="Cortensor Router (direct)",
        provider="cortensor", model="gpt-oss-20b",
        base_url=os.environ.get("CORTENSOR_ROUTER_URL",
                                "http://127.0.0.1:8080/api/v2/completions"),
        api_key_env="CORTENSOR_API_KEY", needs_key=True,
        note="Direct router completions path for operators running a router.",
    ),
    Route(
        id="openrouter", label="OpenRouter", provider="openrouter",
        model=os.environ.get("OPENROUTER_MODEL", "openai/gpt-4.1-mini"),
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY", needs_key=True,
        note="Any OpenRouter model, set OPENROUTER_MODEL to change it.",
    ),
    Route(
        id="openai", label="OpenAI", provider="openai",
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
        base_url="https://api.openai.com/v1",
        api_key_env="OPENAI_API_KEY", needs_key=True,
        note="Standard OpenAI route.",
    ),
    Route(
        id="pollinations", label="Pollinations (zero key, rate limited)",
        provider="openai", model="openai-fast",
        base_url="https://text.pollinations.ai/v1",
        note="Anonymous tier allows about one reply per 45 seconds per "
             "network, so a multi-call agent run will hit HTTP 402. "
             "Kept as a documented experiment, not the demo route.",
    ),
    Route(
        id="echo", label="Echo (wiring check, not a model)",
        provider="echo", model="echo",
        note="Verifies config, storage, and the local runtime. "
             "It does not call a model.",
    ),
]}


def route_status(route: Route) -> dict:
    key_present = bool(os.environ.get(route.api_key_env)) if route.api_key_env else None
    return {
        "id": route.id, "label": route.label, "model": route.model,
        "base_url": route.base_url, "needs_key": route.needs_key,
        "api_key_env": route.api_key_env, "key_present": key_present,
        "note": route.note,
        "ready": (key_present is not False),
    }


def write_config(route: Route, directory: str | Path) -> Path:
    """Write a minimal OpenMinion config for one route and return its path."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    provider_block: dict = {"model": route.model, "timeout_seconds": 300}
    if route.base_url:
        provider_block["base_url"] = route.base_url
    if route.api_key_env:
        provider_block["api_key_env"] = route.api_key_env
        provider_block["api_key"] = ""
    config = {
        "agents": {"openminion": {
            "name": "openminion", "provider": route.provider,
            "role": "delegation ledger triage agent", "system_prompt": "",
        }},
        "providers": {route.provider: provider_block} if route.provider != "echo" else {},
        "default_agent": "openminion",
        "runtime": {"provider_retry_max_attempts": 3},
    }
    path = directory / f"agents-{route.id}.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path
