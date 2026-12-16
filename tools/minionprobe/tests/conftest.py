"""Shared pytest fixtures for MinionProbe tests."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterator

import pytest

from minionprobe.runtime import ManagedProbeRuntime, open_probe_runtime

REPO_ROOT = Path(__file__).resolve().parent.parent
BROKEN_FIXTURE_DIR = REPO_ROOT / "examples" / "broken_agent_project"
DEFAULT_SUITE_PATH = REPO_ROOT / "suites" / "default_regression.yaml"


@pytest.fixture(scope="session")
def mock_probe_runtime() -> Iterator[ManagedProbeRuntime]:
    """Single shared OpenMinion 0.1 APIRuntime + local mock OpenAI HTTP server for fast integration tests."""
    with open_probe_runtime(use_mock=True, action_policy_mode="ask") as managed:
        yield managed


@pytest.fixture()
def broken_project_copy(tmp_path: Path) -> Path:
    """Fresh writable copy of examples/broken_agent_project for patch tests."""
    dst = tmp_path / "broken_agent_project"
    shutil.copytree(BROKEN_FIXTURE_DIR, dst)
    return dst
