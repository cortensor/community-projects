import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


class LocalEnvs:
    """Stand-in for EnvManager: runs tests in this interpreter, no installs."""

    extra: list = []
    python = sys.executable

    def __init__(self):
        self.calls = 0

    def ensure(self, version):
        self.calls += 1
        return Path(sys.executable)


@pytest.fixture
def openminion_config(tmp_path, monkeypatch):
    """An isolated OpenMinion config using the openai provider; returns (path, set_url)."""
    home = tmp_path / "om-home"
    monkeypatch.setenv("OPENMINION_HOME", str(home))
    monkeypatch.setenv("OPENMINION_DATA_ROOT", str(home / ".om"))
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-not-a-key")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    subprocess.run(
        [sys.executable, "-m", "openminion", "config", "init", "--provider", "openai"],
        check=True,
        capture_output=True,
        env=dict(os.environ),
    )
    path = home / ".openminion" / "agents.json"

    def set_url(url: str) -> str:
        data = json.loads(path.read_text())
        data["providers"]["openai"].update(base_url=url, model="fake", timeout_seconds=20)
        path.write_text(json.dumps(data))
        return str(path)

    return set_url
