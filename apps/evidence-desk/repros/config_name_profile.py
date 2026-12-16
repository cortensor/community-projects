#!/usr/bin/env python3
"""agents.default.name != profile key raises UnknownProfileError."""
import json

from _common import WORKDIR
from evidence_desk.config import ProviderSettings, build_config
from openminion import Agent

WORKDIR.mkdir(parents=True, exist_ok=True)
config = build_config(ProviderSettings("echo"), WORKDIR / "state.db")
config["agents"]["default"]["name"] = "evidencedesk"  # looks like a display name
path = WORKDIR / "agents-named.json"
path.write_text(json.dumps(config))

try:
    with Agent(session_id="repro-name", config_path=str(path)) as agent:
        print(agent.run("hello", timeout_seconds=60).text)
except Exception as exc:  # noqa: BLE001 - repro prints whatever happens
    print(type(exc).__name__, exc)
    print("OBSERVED on 0.1.25: UnknownProfileError: Unknown agent profile")
    print("'evidencedesk'. Valid profiles: 'default'.")
