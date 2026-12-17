"""Zero-dependency .env loader so SentinelGate auto-loads local keys safely."""

from __future__ import annotations

import os
from pathlib import Path


def load_local_env(project_root: Path | None = None) -> dict[str, str]:
    """Load key=value pairs from .env into os.environ (without overwriting existing vars)."""

    root = project_root or Path(__file__).resolve().parent.parent
    env_file = root / ".env"
    loaded: dict[str, str] = {}
    if not env_file.exists():
        return loaded

    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val
            loaded[key] = "***"
    return loaded
