from __future__ import annotations

from pathlib import Path

import pytest

from openminion_triage.agent import write_offline_config
from openminion_triage.store import IssueStore

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"


@pytest.fixture(scope="module")
def config_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("openminion") / "agents.json"
    return write_offline_config(target)


@pytest.fixture(scope="module")
def store() -> IssueStore:
    return IssueStore.from_file(FIXTURES)
