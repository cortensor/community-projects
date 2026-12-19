"""Write an OpenMinion agents.json whose agents talk to the Andal gateway.

Each gateway model alias becomes two OpenMinion agents: ``andal-<alias>``
(repairs on) and ``raw-<alias>`` (baseline). The base document comes from
``openminion setup`` so every key OpenMinion expects is present.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path


def agent_id(alias: str, raw: bool) -> str:
    return ("raw-" if raw else "andal-") + alias.replace("/", "-").replace(".", "-")


def _base_document(home: Path) -> dict:
    path = home / ".openminion" / "agents.json"
    if not path.exists():
        env = dict(os.environ, OPENMINION_HOME=str(home), OPENAI_API_KEY=os.environ.get("OPENAI_API_KEY", "andal-local"))
        exe = Path(sys.executable).with_name("openminion.exe" if os.name == "nt" else "openminion")
        subprocess.run([str(exe), "setup", "--provider", "openai", "--model", "andal", "--no-chat"],
                       env=env, check=True, capture_output=True)
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_agents(home: Path, gateway_url: str, aliases: list[str]) -> Path:
    """Create/refresh agents under ``home`` and return the agents.json path."""
    home = home.resolve()
    doc = _base_document(home)
    template = copy.deepcopy(next(iter(doc["agents"].values())))
    agents = {}
    for alias in aliases:
        for raw in (False, True):
            aid = agent_id(alias, raw)
            a = copy.deepcopy(template)
            a["name"] = aid
            a["provider"] = "openai"
            model = ("raw/" if raw else "") + alias
            # The agent-level override is what a plain Agent(agent_id=...) run uses;
            # model_connections only applies when a run names a connection.
            a["provider_config_overrides"] = {
                "model": model, "api_key": os.environ.get("ANDAL_GATEWAY_KEY") or "andal-local", "base_url": gateway_url.rstrip("/"),
                "timeout_seconds": 600, "max_tokens": 2048,
            }
            # the connection id must equal the agent provider: OpenMinion looks the
            # connection up by provider name (profile._resolve_model_connection)
            a["model_connections"] = {
                "openai": {
                    "default": True,
                    "display_name": f"Andal gateway ({'raw' if raw else 'repaired'})",
                    "models": [("raw/" if raw else "") + alias],
                    "provider": "openai",
                    "provider_config_overrides": {
                        "api_key": os.environ.get("ANDAL_GATEWAY_KEY") or "andal-local",
                        "api_key_env": "ANDAL_GATEWAY_KEY",
                        "base_url": gateway_url.rstrip("/"),
                        # generous: the gateway enforces its own deadlines
                        "timeout_seconds": 600,
                        "max_tokens": 2048,
                    },
                }
            }
            agents[aid] = a
    doc["agents"] = agents
    doc["default_agent"] = agent_id(aliases[0], False)
    # The openai adapter reads its key from providers.openai, not from the
    # per-connection override, so the gateway placeholder key lives here too.
    doc["providers"]["openai"].update(
        {"api_key": os.environ.get("ANDAL_GATEWAY_KEY") or "andal-local", "base_url": gateway_url.rstrip("/"), "timeout_seconds": 600, "max_tokens": 2048}
    )
    path = home / ".openminion" / "agents.json"
    # plain utf-8, never a BOM: OpenMinion's loader rejects BOM-prefixed JSON (#1055)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path
