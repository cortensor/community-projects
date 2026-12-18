"""Write the openminion configuration Tallyman runs on, and the brain settings it needs."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# The probe author works in one long, tool-heavy turn. In "interactive" mode the runtime pauses at the
# iteration soft cap and waits for a human "yes"; Tallyman runs unattended, so it extends autonomously within
# fixed bounds. Automatic fact extraction is switched off: one model call per turn that this workflow never uses.
BRAIN_SETTINGS = {
    "adaptive_budget": {"mode": "autonomous", "soft_cap": 32, "extend_by": 12, "max_extensions_per_turn": 2},
    "auto_fact_extraction": {"enabled": False},
}

PRESETS = {
    "venice": ("custom-openai-compatible", "https://api.venice.ai/api/v1", "OPENAI_COMPATIBLE_API_KEY"),
    "cortensor-portal": ("cortensor-portal", None, "CORTENSOR_API_KEY"),
    "openrouter": ("openrouter", None, "OPENROUTER_API_KEY"),
}


def config_file() -> Path:
    return Path(os.environ.get("TALLYMAN_CONFIG", Path.cwd() / ".openminion" / "agents.json"))


# Writing a whole probe script is one long completion; the provider default of 60 s cuts it off mid-answer
# ("openai request timed out: The read operation timed out").
PROVIDER_TIMEOUT_SECONDS = 300


def apply_brain_settings(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    brain = data.setdefault("brain", {})
    for key, value in BRAIN_SETTINGS.items():
        brain.setdefault(key, {}).update(value)
    for provider in (data.get("providers") or {}).values():
        if isinstance(provider, dict) and "timeout_seconds" in provider:
            provider["timeout_seconds"] = max(int(provider["timeout_seconds"]), PROVIDER_TIMEOUT_SECONDS)
    for agent in (data.get("agents") or {}).values():
        for conn in (agent.get("model_connections") or {}).values():
            conn.setdefault("provider_config_overrides", {})["timeout_seconds"] = PROVIDER_TIMEOUT_SECONDS
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def init(preset: str, model: str, extra_models: list[str]) -> Path:
    provider, base_url, key_env = PRESETS[preset]
    if not os.environ.get(key_env) and not (preset == "venice" and os.environ.get("VENICE_API_KEY")):
        raise SystemExit(f"set {key_env} first")
    env = dict(os.environ)
    if preset == "venice" and not env.get("OPENAI_COMPATIBLE_API_KEY"):
        env["OPENAI_COMPATIBLE_API_KEY"] = env["VENICE_API_KEY"]
    base = [sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", provider]
    if base_url:
        base += ["--base-url", base_url]
    for i, m in enumerate([model, *extra_models]):
        cmd = base + ["--model", m] + (["--add-model"] if i else [])
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        if r.returncode != 0:
            raise SystemExit(r.stderr or r.stdout)
    path = config_file()
    apply_brain_settings(path)
    return path


def retarget(src: Path, dest_root: Path) -> Path:
    """Copy a config into another data root. `openminion setup` writes an absolute `storage.path`, which the
    OPENMINION_DATA_ROOT variable does not override, so a plain copy would share the session database."""
    data = json.loads(src.read_text(encoding="utf-8"))
    storage = data.get("storage")
    if isinstance(storage, dict) and storage.get("path"):
        storage["path"] = str(dest_root / "state" / "openminion.db")
    dest_root.mkdir(parents=True, exist_ok=True)
    out = dest_root / "agents.json"
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return out
