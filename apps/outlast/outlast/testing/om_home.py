"""An isolated OpenMinion home, so tests and demos never touch the user's own config."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _cli() -> str:
    return str(Path(sys.executable).parent / "openminion")


def make_home(root: Path, *, base_url: str, model: str = "stub-1") -> dict[str, str]:
    """Create an OpenMinion home under `root` that talks to an OpenAI-compatible `base_url`.

    Returns the environment variables a process must set to use it.
    """
    root.mkdir(parents=True, exist_ok=True)
    env = {"OPENMINION_HOME": str(root), "OPENAI_COMPATIBLE_API_KEY": "offline-stub-key"}
    done = subprocess.run(
        [
            _cli(), "setup",
            "--provider", "custom-openai-compatible",
            "--base-url", base_url,
            "--model", model,
            "--no-chat",
        ],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=120,
    )
    if done.returncode != 0:
        raise RuntimeError(f"openminion setup failed: {done.stdout[-500:]}{done.stderr[-500:]}")
    return env
