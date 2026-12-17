"""Shared pytest fixtures for Minion X-Ray tests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass(frozen=True, slots=True)
class OpenMinionTestEnv:
    """Paths and environment details for one isolated OpenMinion sandbox."""

    home: Path
    data_root: Path
    config_path: Path
    storage_path: Path
    workspace_dir: Path


@pytest.fixture
def tmp_db_path(tmp_path: Path) -> Path:
    """Return an isolated SQLite database path under ``tmp_path``."""

    return tmp_path / "minion_xray_test.db"


@pytest.fixture
def isolated_openminion_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> OpenMinionTestEnv:
    """Isolate OpenMinion state and generate a minimal offline ``echo`` config."""

    home = tmp_path / "openminion_home"
    data_root = tmp_path / "openminion_data"
    workspace_dir = tmp_path / "workspace"
    storage_path = tmp_path / "openminion_state" / "state.db"
    for directory in (home, data_root, workspace_dir, storage_path.parent):
        directory.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("OPENMINION_HOME", str(home))
    monkeypatch.setenv("OPENMINION_DATA_ROOT", str(data_root))
    monkeypatch.delenv("OPENMINION_GENERATED_ROOT", raising=False)

    config_path = home / "agents.json"
    config = {
        "agents": {
            "default": {
                "name": "default",
                "provider": "echo",
                "default_channel": "console",
            }
        },
        "default_agent": "default",
        "runtime": {
            "log_level": "ERROR",
            "tool_workspace_root": str(workspace_dir),
        },
        "storage": {"path": str(storage_path)},
    }
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return OpenMinionTestEnv(
        home=home,
        data_root=data_root,
        config_path=config_path,
        storage_path=storage_path,
        workspace_dir=workspace_dir,
    )
