"""Provider wiring. Every run records a ProviderInfo so reports can never blur
MOCK / generic OpenAI-compatible / real Cortensor Portal."""
from __future__ import annotations
import json, os, subprocess, sys, tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProviderInfo:
    kind: str                 # "mock" | "openai-compatible" | "cortensor-portal"
    model: str
    base_url: str
    real_model: bool          # False only for the mock server

    def label(self) -> str:
        return f"{self.kind}:{self.model}" + ("" if self.real_model else " [MOCK, not a real model]")


def _om(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, OPENMINION_HOME=str(home))
    return subprocess.run([sys.executable, "-m", "openminion", *args], env=env,
                          capture_output=True, text=True, timeout=120)


def make_config(kind: str, *, base_url: str | None = None, model: str | None = None,
                key_env: str | None = None) -> tuple[Path, ProviderInfo]:
    """Create an isolated OpenMinion home + config; returns (config_path, ProviderInfo)."""
    home = Path(tempfile.mkdtemp(prefix="tripwire-home-"))
    cfg_path = home / ".openminion" / "agents.json"
    if kind == "cortensor-portal":
        if not os.environ.get("CORTENSOR_API_KEY"):
            raise RuntimeError("CORTENSOR_API_KEY is not set; cannot run against Cortensor Portal")
        r = _om(home, "setup", "--provider", "cortensor-portal", "--no-chat", *(["--model", model] if model else []))
        if r.returncode != 0:
            raise RuntimeError(f"openminion setup failed: {r.stdout[-400:]} {r.stderr[-400:]}")
        cfg = json.loads(cfg_path.read_text())
        info = ProviderInfo("cortensor-portal", model or "oss-20b", "https://api.cortensor.app/v1", True)
        return cfg_path, info
    r = _om(home, "config", "init", "--provider", "openai", "--force")
    if r.returncode != 0:
        raise RuntimeError(f"openminion config init failed: {r.stdout[-400:]} {r.stderr[-400:]}")
    cfg = json.loads(cfg_path.read_text())
    prov = cfg["providers"]["openai"]
    prov["base_url"] = base_url or prov["base_url"]
    if model:
        prov["model"] = model
    if key_env:
        prov["api_key_env"] = key_env
    cfg_path.write_text(json.dumps(cfg, indent=2))
    is_mock = kind == "mock"
    if is_mock:
        os.environ.setdefault("OPENAI_API_KEY", "mock-key")
    return cfg_path, ProviderInfo(kind, prov.get("model", "unknown"), prov["base_url"], not is_mock)
