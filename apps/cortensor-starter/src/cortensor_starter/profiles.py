"""Model profiles and the project-local OpenMinion config.

Four OpenMinion agents, one per way of reaching a model:

- offline: the built-in echo provider. No model, no network. For wiring checks and tests.
- local:   Ollama on this machine. Keyless. llama3.1 (tested) when pulled, else Gemma 4, else the best tool-calling model.
- portal:  Cortensor Portal (hosted, OpenAI-compatible). Needs CORTENSOR_API_KEY.
- router:  your own Cortensor router node. Needs CORTENSOR_ROUTER_URL and CORTENSOR_SESSION_ID.

`starter init` builds the config with the official `openminion config init`, then adds
these agents in the same shape `openminion setup` writes, so the config stays readable
with the OpenMinion CLI (`openminion config show`).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paths import StarterPaths

PORTAL_BASE_URL = "https://api.cortensor.app/v1"
PORTAL_SITE = "https://portal.cortensor.network"  # self-serve sign-up and free API keys
PORTAL_DEFAULT_MODEL = "oss-20b"
ROUTER_DEFAULT_MODEL = "gpt-oss-20b"
LOCAL_TIMEOUT_SECONDS = 300  # CPU models need far more than the 60 s default (#898)
PORTAL_TIMEOUT_SECONDS = 480  # OpenMinion's documented Portal default
# The invite on cortensor.network. discord.gg/cortensor, which the Hackathon #5 docs and
# DoraHacks page link, returned "Unknown Invite" from Discord's API on 2026-12-14.
CORTENSOR_DISCORD = "https://discord.gg/gPHh6wtZyK"


@dataclass
class Profile:
    id: str
    label: str
    provider: str
    model: str
    ready: bool
    needs: str = ""
    notes: list[str] = field(default_factory=list)


def describe_profiles(env: dict[str, str], local_model: str | None) -> dict[str, Profile]:
    """Decide which profiles can run on this machine right now."""
    portal_key = env.get("CORTENSOR_API_KEY", "").strip()
    router_url = env.get("CORTENSOR_ROUTER_URL", "").strip()
    router_session = env.get("CORTENSOR_SESSION_ID", "").strip()
    profiles = {
        "offline": Profile("offline", "Echo provider (no model)", "echo", "echo", True),
        "local": Profile(
            "local",
            "Local Ollama",
            "ollama",
            local_model or "",
            ready=bool(local_model),
            needs="" if local_model else "a pulled Ollama model that can call tools (for example `ollama pull llama3.1:8b`, the tested one)",
        ),
        "portal": Profile(
            "portal",
            "Cortensor Portal",
            "openai",
            env.get("STARTER_PORTAL_MODEL", "").strip() or PORTAL_DEFAULT_MODEL,
            ready=bool(portal_key),
            needs="" if portal_key else f"CORTENSOR_API_KEY (a free key from {PORTAL_SITE})",
        ),
        "router": Profile(
            "router",
            "Your Cortensor router",
            "cortensor",
            env.get("STARTER_ROUTER_MODEL", "").strip() or ROUTER_DEFAULT_MODEL,
            ready=bool(router_url and router_session),
            needs=""
            if router_url and router_session
            else "CORTENSOR_ROUTER_URL and CORTENSOR_SESSION_ID (your own router node and session)",
        ),
    }
    return profiles


def _agent_entry(name: str, provider: str, connections: dict[str, Any] | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "default_channel": "console",
        "name": name,
        "provider": provider,
        "role": "",
        "system_prompt": "",
        "thinking": "",
    }
    if connections:
        entry["model_connections"] = connections
        # OpenMinion 0.1.26 applies a model connection's overrides only when a run names
        # that connection. A plain run of the agent uses the agent's own
        # provider_config_overrides, so the default route's settings go there too, as
        # `openminion setup` does. Without this the router profile's URL and session id
        # were silently ignored and runs fell back to session 1 (#1133).
        default = next((conn for conn in connections.values() if conn.get("default")), None)
        if default is not None:
            overrides = dict(default.get("provider_config_overrides") or {})
            models = default.get("models") or []
            if models:
                overrides["model"] = str(models[0])
            entry["provider_config_overrides"] = overrides
    return entry


def agent_entries(profiles: dict[str, Profile], env: dict[str, str]) -> dict[str, dict[str, Any]]:
    """OpenMinion agent profiles, mirroring what `openminion setup` writes."""
    ollama_url = env.get("OLLAMA_HOST", "").strip() or "http://127.0.0.1:11434"
    if "://" not in ollama_url:
        ollama_url = f"http://{ollama_url}"
    agents: dict[str, dict[str, Any]] = {"offline": _agent_entry("offline", "echo")}
    local = profiles["local"]
    if local.model:
        agents["local"] = _agent_entry(
            "local",
            "ollama",
            {
                "ollama": {
                    "default": True,
                    "display_name": "Ollama",
                    "models": [local.model],
                    "provider": "ollama",
                    "provider_config_overrides": {
                        "base_url": ollama_url,
                        "timeout_seconds": LOCAL_TIMEOUT_SECONDS,
                    },
                }
            },
        )
    portal = profiles["portal"]
    agents["portal"] = _agent_entry(
        "portal",
        "openai",
        {
            "cortensor-portal": {
                "default": True,
                "display_name": "Cortensor Portal",
                "models": [portal.model],
                "provider": "openai",
                "provider_config_overrides": {
                    "api_key": "",
                    "api_key_env": "CORTENSOR_API_KEY",
                    "base_url": PORTAL_BASE_URL,
                    "provider_identity": {
                        "model_family": "oss",
                        "service_vendor": "cortensor",
                        "transport_adapter": "openai_chat",
                        "wire_protocol_family": "openai_chat_completions",
                    },
                    "timeout_seconds": PORTAL_TIMEOUT_SECONDS,
                },
            }
        },
    )
    router = profiles["router"]
    router_overrides: dict[str, Any] = {"api_key_env": "CORTENSOR_API_KEY"}
    if env.get("CORTENSOR_ROUTER_URL", "").strip():
        router_overrides["base_url"] = env["CORTENSOR_ROUTER_URL"].strip()
    session = env.get("CORTENSOR_SESSION_ID", "").strip()
    if session.isdigit() and int(session) > 0:
        router_overrides["session_id"] = int(session)
    agents["router"] = _agent_entry(
        "router",
        "cortensor",
        {
            "cortensor-router": {
                "default": True,
                "display_name": "Cortensor Router (direct)",
                "models": [router.model],
                "provider": "cortensor",
                "provider_config_overrides": router_overrides,
            }
        },
    )
    return agents


def default_agent(profiles: dict[str, Profile]) -> str:
    """The runtime's default agent must be one whose provider can start.

    OpenMinion 0.1.26 builds the default agent's provider when the runtime starts,
    so a key-less Portal default breaks every run, even local ones.
    """
    return "local" if profiles["local"].ready else "offline"


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def runtime_patch(profiles: dict[str, Profile]) -> dict[str, Any]:
    patch: dict[str, Any] = {
        "runtime": {
            # Run in this process and never leave a daemon behind (#603 shows how a
            # daemon-routed failure poisons later sessions).
            "process_mode": "single-process",
            "daemon_auto_start": False,
        },
        "providers": {
            "ollama": {"timeout_seconds": LOCAL_TIMEOUT_SECONDS},
            "openai": {
                "api_key": "",
                "api_key_env": "CORTENSOR_API_KEY",
                "base_url": PORTAL_BASE_URL,
                "timeout_seconds": PORTAL_TIMEOUT_SECONDS,
            },
        },
    }
    if profiles["local"].model:
        patch["providers"]["ollama"]["model"] = profiles["local"].model
    patch["providers"]["openai"]["model"] = profiles["portal"].model
    return patch


def run_openminion(args: list[str], paths: StarterPaths) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, OPENMINION_HOME=str(paths.openminion_home))
    env.pop("OPENMINION_CONFIG_PATH", None)
    env.pop("OPENMINION_DATA_ROOT", None)
    return subprocess.run(
        [sys.executable, "-m", "openminion", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def write_config(paths: StarterPaths, profiles: dict[str, Profile], env: dict[str, str], *, force: bool) -> Path:
    """Create or refresh `.starter/home/.openminion/agents.json`."""
    paths.openminion_home.mkdir(parents=True, exist_ok=True)
    if force or not paths.config.is_file():
        init_args = ["config", "init", "--provider", "echo"]
        if paths.config.is_file():
            init_args.append("--force")
        result = run_openminion(init_args, paths)
        if result.returncode != 0:
            raise RuntimeError(
                "`openminion config init` failed:\n" + (result.stderr or result.stdout).strip()
            )
    config = json.loads(paths.config.read_text(encoding="utf-8"))
    _deep_merge(config, runtime_patch(profiles))
    config["agents"] = agent_entries(profiles, env)
    config["default_agent"] = default_agent(profiles)
    paths.config.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return paths.config


def configured_agents(paths: StarterPaths) -> dict[str, Any]:
    if not paths.config.is_file():
        return {}
    config = json.loads(paths.config.read_text(encoding="utf-8"))
    return dict(config.get("agents", {}))


def configured_model(paths: StarterPaths, profile_id: str) -> str:
    agent = configured_agents(paths).get(profile_id, {})
    for connection in (agent.get("model_connections") or {}).values():
        models = connection.get("models") or []
        if models:
            return str(models[0])
    return "echo" if profile_id == "offline" else ""
