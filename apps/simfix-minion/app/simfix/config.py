"""Writes an OpenMinion agents.json for one provider, using OpenMinion's own `setup` command."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# provider preset -> (env var with the key, suggested model)
PRESETS = {
    "cortensor-portal": ("CORTENSOR_API_KEY", "oss-20b"),
    "groq": ("GROQ_API_KEY", "openai/gpt-oss-120b"),
    # Google AI Studio key (free tier, no card), through Gemini's OpenAI-compatible endpoint.
    "gemini": ("GEMINI_API_KEY", "gemini-flash-latest"),
    "cerebras": ("CEREBRAS_API_KEY", "gpt-oss-120b"),
    "openrouter": ("OPENROUTER_API_KEY", "openai/gpt-4.1-mini"),
    "openai": ("OPENAI_API_KEY", "gpt-4.1-mini"),
    "ollama": ("", "llama3.1"),
}

# Seconds between model requests by default, to stay inside free-tier token limits (see pacer.py).
DEFAULT_PACE = {"groq": 30.0, "gemini": 7.0, "openrouter": 4.0, "cerebras": 13.0}

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def setup_env(home: Path) -> None:
    """Point OpenMinion's state at a project-local folder (must run before openminion imports state)."""
    os.environ.setdefault("OPENMINION_DATA_ROOT", str(Path(home).resolve() / "data"))


def make_config(home: Path, provider: str, model: str | None = None, base_url: str | None = None) -> Path:
    home = Path(home).resolve()
    home.mkdir(parents=True, exist_ok=True)
    cfg = home / ".openminion" / "agents.json"
    env = dict(os.environ)
    env.setdefault("OPENMINION_DATA_ROOT", str(home / "data"))
    preset = "openai" if provider in ("mock", "gemini") else provider
    key_env, default_model = PRESETS.get(provider if provider == "gemini" else preset, ("", ""))
    if provider == "gemini":
        key = os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise RuntimeError("export GEMINI_API_KEY first (free key from Google AI Studio)")
        env["OPENAI_API_KEY"] = key
        os.environ["OPENAI_API_KEY"] = key       # the openai preset reads this at run time
        base_url = base_url or GEMINI_BASE_URL
    if provider == "mock":
        env["OPENAI_API_KEY"] = "sk-mock-not-a-real-key"
        os.environ.setdefault("OPENAI_API_KEY", "sk-mock-not-a-real-key")
        model = model or "mock-model"
    model = model or default_model
    cmd = [sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", preset]
    if model:
        cmd += ["--model", model]
    r = subprocess.run(cmd, cwd=home, env=env, capture_output=True, text=True)
    if r.returncode != 0 or not cfg.is_file():
        raise RuntimeError(f"openminion setup failed:\n{r.stdout}\n{r.stderr}")
    if base_url:
        set_base_url(cfg, base_url)
    # Free-tier models can think for over a minute; the 60s preset default
    # aborts runs mid-flight, so give the provider room.
    c = json.loads(cfg.read_text())
    c["providers"][preset]["timeout_seconds"] = 240
    cfg.write_text(json.dumps(c, indent=2))
    return cfg


def _preset_of(c: dict) -> str:
    return c["agents"]["openminion"]["provider"]


def get_base_url(cfg: Path) -> str:
    c = json.loads(Path(cfg).read_text())
    preset = _preset_of(c)
    for conn in c["agents"]["openminion"].get("model_connections", {}).values():
        if conn.get("provider") == preset:
            url = conn.get("provider_config_overrides", {}).get("base_url")
            if url:
                return url
    return c["providers"][preset]["base_url"]


def set_base_url(cfg: Path, base_url: str) -> None:
    c = json.loads(Path(cfg).read_text())
    preset = _preset_of(c)
    c["providers"][preset]["base_url"] = base_url
    for agent in c.get("agents", {}).values():
        for conn in agent.get("model_connections", {}).values():
            if conn.get("provider") == preset:
                conn.setdefault("provider_config_overrides", {})["base_url"] = base_url
    Path(cfg).write_text(json.dumps(c, indent=2))
