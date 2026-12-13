import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
TASKS = ROOT / "tasks"
TASK_NAMES = sorted(p.name for p in TASKS.iterdir() if (p / "task.json").is_file())

_HOME = Path(tempfile.mkdtemp(prefix="simfix-test-"))
os.environ["OPENMINION_DATA_ROOT"] = str(_HOME / "data")
os.environ.setdefault("OPENAI_API_KEY", "sk-mock-not-a-real-key")


@pytest.fixture(scope="session")
def home() -> Path:
    return _HOME


@pytest.fixture(scope="session")
def mock_fix(home):
    """Real OpenMinion config pointed at the scripted mock model."""
    from simfix.config import make_config
    from simfix.mock_llm import start_background
    log = home / "mock_fix.jsonl"
    srv, url = start_background(TASKS, log, "fix")
    cfg = make_config(home / "fix", "mock", base_url=url)
    yield {"config": str(cfg), "log": log}
    srv.shutdown()


@pytest.fixture(scope="session")
def mock_wrong_first(home):
    from simfix.config import make_config
    from simfix.mock_llm import start_background
    log = home / "mock_wrong.jsonl"
    srv, url = start_background(TASKS, log, "wrong_first")
    cfg = make_config(home / "wrong", "mock", base_url=url)
    yield {"config": str(cfg), "log": log}
    srv.shutdown()
