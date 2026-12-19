"""The public CI workflow: it can be started by hand, and it runs the judges' demo script under bash 3.2."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_ci_can_be_started_by_hand():
    triggers = CI.split("\npermissions:", 1)[0]
    assert "\n  workflow_dispatch:" in triggers


def test_ci_runs_the_demo_script_check_under_bash_3_2():
    runs = [line.strip() for line in CI.splitlines() if line.strip().startswith("run: ")]
    assert any("bash:3.2" in run and "scripts/check_demo_shell.sh" in run for run in runs)


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
def test_demo_script_check_passes_with_a_stand_in_docker():
    done = subprocess.run(["bash", str(ROOT / "scripts" / "check_demo_shell.sh")], capture_output=True, text=True, check=False,
                          timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip().endswith("check_demo_shell: ok")


def test_ci_installs_the_wheel_and_sweeps_from_an_empty_folder():
    """ADR 0028: the one-line uvx command runs the installed package, so CI checks the wheel, not the checkout."""
    job = CI.split("\n  wheel-from-empty-folder:", 1)[1].split("\n  demo-shell-bash32:", 1)[0]
    assert "uv build --wheel" in job and "sweep --fixture" in job and "--reader labels" in job
    assert "uv sync" not in job, "the job must not use the checkout's environment"
