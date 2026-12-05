import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def demo_repo(tmp_path_factory) -> Path:
    target = tmp_path_factory.mktemp("repo") / "weather-cli"
    subprocess.run([str(ROOT / "scripts" / "make_demo_repo.sh"), str(target)], check=True, capture_output=True)
    return target
