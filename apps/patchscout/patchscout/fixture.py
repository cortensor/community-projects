"""Creates a reproducible local git repository with intentional pre-merge hazards."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def create_demo_pr_fixture(target_dir: Path) -> Path:
    """Create a 2-commit git repo where HEAD introduces realistic security & test hazards."""

    root = target_dir.resolve()
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-b", "main")
    git("config", "user.email", "builder@patchscout.local")
    git("config", "user.name", "PatchScout Fixture")

    (root / "src").mkdir()
    (root / "tests").mkdir()

    # Commit 1: clean baseline
    (root / "src" / "webhook.py").write_text(
        '"""Outbound webhook dispatcher."""\n\n'
        "import httpx\n\n"
        "def send_event(url: str, payload: dict) -> int:\n"
        "    resp = httpx.post(url, json=payload, timeout=10.0)\n"
        "    return resp.status_code\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_webhook.py").write_text(
        "def test_placeholder():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "chore: initial clean webhook baseline")

    # Commit 2: risky PR commit (shell=True, verify=False, bare except, unpaired billing.py)
    (root / "src" / "webhook.py").write_text(
        '"""Outbound webhook dispatcher with risky debug shortcut."""\n\n'
        "import httpx\n"
        "import subprocess\n\n"
        "def send_event(url: str, payload: dict) -> int:\n"
        "    # Risky: disabled TLS verification for staging debug\n"
        "    resp = httpx.post(url, json=payload, timeout=10.0, verify=False)\n"
        "    return resp.status_code\n\n"
        "def run_post_hook(hook_cmd: str) -> str:\n"
        "    try:\n"
        "        return subprocess.check_output(hook_cmd, shell=True, text=True)\n"
        "    except:\n"
        '        return "hook-failed"\n',
        encoding="utf-8",
    )
    (root / "src" / "billing_sync.py").write_text(
        '"""New billing exporter missing unit tests and using dynamic eval."""\n\n'
        "def compute_discount(expr: str) -> float:\n"
        "    return float(eval(expr))\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "feat(pr-42): add post-hook runner and dynamic billing discount")
    return root
