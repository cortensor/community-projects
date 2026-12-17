from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from cortensor_starter.paths import StarterPaths

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> StarterPaths:
    """A throwaway copy of the project root, so tests never touch the real .starter/."""
    root = tmp_path / "project"
    root.mkdir()
    shutil.copy(PROJECT_ROOT / "pyproject.toml", root / "pyproject.toml")
    monkeypatch.setenv("STARTER_ROOT", str(root))
    monkeypatch.delenv("OPENMINION_CONFIG_PATH", raising=False)
    monkeypatch.delenv("OPENMINION_DATA_ROOT", raising=False)
    for name in ("CORTENSOR_API_KEY", "CORTENSOR_ROUTER_URL", "CORTENSOR_SESSION_ID", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    return StarterPaths(root=root)


@pytest.fixture
def clean_env() -> dict[str, str]:
    keep = ("PATH", "HOME", "OLLAMA_HOST")
    return {key: os.environ[key] for key in keep if key in os.environ}
