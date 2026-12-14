"""Provider configuration for PR Saring.

Builds the OpenMinion ``agents.json`` the SDK reads, from environment
variables, so the agent runs against any OpenAI-compatible endpoint
without editing files. No secret is ever written to disk by this module:
the API key is read from the environment at run time.

Supported providers (``PR_SARING_PROVIDER``):

- ``pollinations`` (default) — free, no key needed.
  https://text.pollinations.ai/openai, model ``openai``.
  Anonymous tier is 100 replies/day per IP, so it is a fallback, not a
  workhorse.
- ``openrouter`` — free account key, no card.
  https://openrouter.ai/api/v1, model
  ``nvidia/nemotron-3-ultra-550b-a55b:free`` (proven with this SDK by the
  Go-Live Gate entry). Key from ``OPENAI_COMPATIBLE_API_KEY``.
- ``github-models`` — free tier of GitHub Models, needs a GitHub token.
  https://models.github.ai/inference, model ``openai/gpt-4.1-mini``.
  The key is read from ``GITHUB_TOKEN`` or from ``gh auth token``.
- ``local`` — a local OpenAI-compatible server (llama.cpp / Ollama).
  http://127.0.0.1:8080/v1, model set by ``PROVIDER_MODEL``.
- ``custom`` — any endpoint, set ``PROVIDER_BASE_URL`` / ``PROVIDER_MODEL``.

Any provider can be overridden with ``PROVIDER_BASE_URL``,
``PROVIDER_MODEL`` and ``PROVIDER_API_KEY`` (or ``OPENAI_COMPATIBLE_API_KEY``).
"""

from __future__ import annotations

import json
import os
import subprocess

PRESETS: dict[str, dict[str, str]] = {
    "pollinations": {
        "base_url": "https://text.pollinations.ai/openai",
        "model": "openai",
        "api_key": "not-needed",
    },
    "openrouter": {
        # Proven with this SDK by the Go-Live Gate entry (Cortensor #5):
        # free model, no card needed, key from a free OpenRouter account.
        "base_url": "https://openrouter.ai/api/v1",
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "api_key": "",
    },
    "github-models": {
        "base_url": "https://models.github.ai/inference",
        "model": "openai/gpt-4.1-mini",
        "api_key": "",
    },
    "local": {
        "base_url": "http://127.0.0.1:8080/v1",
        "model": "qwen2.5-0.5b",
        "api_key": "not-needed",
    },
}


def resolve_provider() -> dict[str, str]:
    """Resolve base_url / model / api_key from env + preset."""
    name = os.environ.get("PR_SARING_PROVIDER", "pollinations").strip().lower()
    preset = dict(PRESETS.get(name, PRESETS["pollinations"]))
    base_url = os.environ.get("PROVIDER_BASE_URL", preset["base_url"])
    model = os.environ.get("PROVIDER_MODEL", preset["model"])
    api_key = (
        os.environ.get("PROVIDER_API_KEY")
        or os.environ.get("OPENAI_COMPATIBLE_API_KEY")
        or preset.get("api_key", "")
    )
    if name == "github-models" and not api_key:
        api_key = _github_token()
    return {"name": name, "base_url": base_url, "model": model, "api_key": api_key}


def _github_token() -> str:
    """Read the GitHub CLI token (used for the GitHub Models free tier)."""
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        return token
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=30
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def build_config(provider: dict[str, str]) -> dict:
    """Build the minimal agents.json dict for one agent + one provider."""
    return {
        "default_agent": "pr-saring",
        "providers": {
            "openai": {
                "api_key": "",
                "api_key_env": "OPENAI_COMPATIBLE_API_KEY",
                "base_url": provider["base_url"],
                "http_connection_reuse_enabled": True,
                "max_tokens": 0,
                "model": provider["model"],
                "temperature": 0.2,
                "timeout_seconds": 120,
                "tool_call_strategy": "hybrid",
            }
        },
        "agents": {
            "pr-saring": {
                "name": "pr-saring",
                # The SDK's inbound-authenticity check denies runs whose
                # channel is empty (reason=invalid_channel). The CLI sets
                # channel "console"; the Python Agent API does not, so the
                # profile must declare it. Without this line every
                # agent.run() fails before the model is even called.
                "default_channel": "console",
                "provider": "openai",
                "model_connections": {
                    "custom-openai-compatible": {
                        "default": True,
                        "display_name": "Custom OpenAI-compatible endpoint",
                        "models": [provider["model"]],
                        "provider": "openai",
                        "provider_config_overrides": {
                            "api_key": "",
                            "api_key_env": "OPENAI_COMPATIBLE_API_KEY",
                            "base_url": provider["base_url"],
                        },
                    }
                },
            }
        },
        "runtime": {
            "agent_loop_max_steps": 40,
            "agent_loop_tool_result_max_chars": 4000,
        },
    }


def ensure_config(workdir: str, provider: dict[str, str]) -> str:
    """Write agents.json under <workdir>/.openminion/ and return its path."""
    conf_dir = os.path.join(workdir, ".openminion")
    os.makedirs(conf_dir, exist_ok=True)
    path = os.path.join(conf_dir, "agents.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(build_config(provider), fh, indent=2)
    return path
