"""1-Command Automated OpenMinion 0.1 Provider Setup & Diagnostics for SentinelGate.

Priority order:
  1. CORTENSOR_API_KEY  -> cortensor-portal (oss-20b)
  2. OPENROUTER_API_KEY -> openrouter (google/gemma-3-27b-it:free, or OPENROUTER_MODEL)
  3. Local Ollama       -> ollama (first pulled model or qwen2.5:3b)
  4. Offline Smoke      -> echo (zero-key deterministic smoke mode)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from sentinelgate.env_loader import load_local_env

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_ROOT = PROJECT_ROOT / ".sentinelgate_data"
OPENMINION_HOME = DATA_ROOT / "openminion_home"
CONFIG_PATH = OPENMINION_HOME / "config.json"


def _detect_ollama_model() -> str | None:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models") or []
            if models:
                return str(models[0].get("name", "qwen2.5:3b"))
    except Exception:
        return None
    return None


def _run_om(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "openminion", *args]
    return subprocess.run(
        cmd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def configure_best_provider() -> dict[str, str]:
    load_local_env(PROJECT_ROOT)
    OPENMINION_HOME.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["OPENMINION_HOME"] = str(OPENMINION_HOME)
    env["OPENMINION_DATA_ROOT"] = str(OPENMINION_HOME / ".openminion")

    if env.get("CORTENSOR_API_KEY"):
        provider = "cortensor-portal"
        model = env.get("CORTENSOR_MODEL", "oss-20b")
        res = _run_om(
            ["--config", str(CONFIG_PATH), "setup", "--provider", provider, "--model", model, "--no-chat"],
            env,
        )
    elif env.get("OPENROUTER_API_KEY"):
        provider = "openrouter"
        model = env.get("OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
        res = _run_om(
            ["--config", str(CONFIG_PATH), "setup", "--provider", provider, "--model", model, "--no-chat"],
            env,
        )
    elif ollama_model := _detect_ollama_model():
        provider = "ollama"
        model = ollama_model
        res = _run_om(
            ["--config", str(CONFIG_PATH), "setup", "--provider", provider, "--model", model, "--no-chat"],
            env,
        )
    else:
        provider = "echo"
        model = "echo-smoke"
        res = _run_om(
            ["--config", str(CONFIG_PATH), "config", "init", "--provider", "echo", "--force"],
            env,
        )

    doctor = _run_om(["--config", str(CONFIG_PATH), "doctor", "--json"], env)
    doctor_path = DATA_ROOT / "doctor.json"
    doctor_path.write_text(doctor.stdout or doctor.stderr, encoding="utf-8")

    summary = {
        "provider": provider,
        "model": model,
        "config_path": str(CONFIG_PATH),
        "setup_exit_code": str(res.returncode),
        "doctor_exit_code": str(doctor.returncode),
        "doctor_report": str(doctor_path),
    }
    if res.returncode != 0:
        summary["setup_stderr"] = (res.stderr or res.stdout)[:400]
    return summary


if __name__ == "__main__":
    info = configure_best_provider()
    print(json.dumps(info, indent=2))
