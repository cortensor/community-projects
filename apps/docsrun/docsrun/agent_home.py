"""Config for the investigator agent itself (separate from the sandboxes it inspects)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .sandbox import ModelEndpoint

# Internal LLM passes we turn off for the investigator; each costs one sequential model call per turn.
SLIM_BRAIN = {
    "auto_fact_extraction": {"enabled": False},
    "reflection": {"enabled": False},
    "mission": {"enabled": False},
    "outcome_attribution": {"enabled": False},
    "metactl": {"enabled": False},
}


def prepare(home: Path, endpoint: ModelEndpoint, slim: bool = True, turn_timeout: int = 300) -> Path:
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    cfg_path = home / ".openminion" / "agents.json"
    if not cfg_path.exists():
        env = {**os.environ, "HOME": str(home), "CORTENSOR_API_KEY": endpoint.api_key}
        exe = Path(sys.executable).parent / "openminion"
        subprocess.run([str(exe), "setup", "--provider", "cortensor-portal", "--model", "gemma4", "--no-chat"],
                       cwd=home, env=env, check=True, capture_output=True, timeout=120)
    cfg = json.loads(cfg_path.read_text())
    for agent in cfg.get("agents", {}).values():
        for conn in agent.get("model_connections", {}).values():
            conn["models"] = [endpoint.model]
            conn.setdefault("provider_config_overrides", {})["base_url"] = endpoint.base_url
    prov = cfg.setdefault("providers", {}).setdefault("openai", {})
    prov.update(base_url=endpoint.base_url, model=endpoint.model)
    # 0.1.25 fits Agent(instructions=...) into an identity budget of about 150 tokens by default and marks the
    # cut only inside the prompt ("...[truncated]"); our rules and the case facts need more.
    cfg.setdefault("context", {})["identity_budget"] = {"total_tokens": 4000, "section_caps": {"identity": 4000}}
    rt = cfg.setdefault("runtime", {})
    rt.update(chat_turn_timeout_seconds=turn_timeout, brain_turn_timeout_seconds=turn_timeout)
    # 0.1.25 caps one turn at 100k model tokens; an investigation with 5 tool calls re-sends ~5k tokens of
    # system prompt and tool schemas per call, so we allow 250k.
    budgets = {"max_ticks_per_user_turn": int(rt.get("agent_loop_max_steps", 100)), "max_tool_calls": 160,
               "max_a2a_calls": 2, "max_total_llm_tokens": 250_000, "max_elapsed_ms": turn_timeout * 1000}
    if slim:
        cfg["brain"] = {**SLIM_BRAIN, "budgets": budgets}
        rt["memory_enabled"] = False
        cfg.setdefault("self_improvement", {})["enabled"] = False
    else:
        cfg["brain"] = {"budgets": budgets}
    cfg_path.write_text(json.dumps(cfg, indent=1))
    os.environ["CORTENSOR_API_KEY"] = endpoint.api_key
    return cfg_path
