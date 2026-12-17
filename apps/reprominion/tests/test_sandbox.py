from __future__ import annotations

import sys
from pathlib import Path

import pytest

from reprominion.sandbox import (
    Sandbox,
    SandboxError,
    format_run_log,
    scrubbed_env,
    validate_script,
)


CLEAN_SCRIPT = """\
from openminion import Agent, tool

assert 1 + 1 == 2
print("OK: bug not reproduced")
"""


def test_clean_script_passes_guard():
    assert validate_script(CLEAN_SCRIPT) == []


@pytest.mark.parametrize(
    "snippet",
    [
        "import subprocess",
        "import socket",
        "import requests",
        "import urllib.request",
        "os.system('ls')",
        "eval('1+1')",
        "exec('x=1')",
        "shutil.rmtree('/tmp/x')",
        "open('/etc/passwd')",
        "p = '~/secret'",
        "Path.home()",
        "assert False",
    ],
)
def test_guard_rejects_dangerous_snippets(snippet):
    violations = validate_script(f"print('x')\n{snippet}\n")
    assert violations, snippet


def test_guard_allows_paths_inside_cwd():
    script = "from pathlib import Path\nPath('repro_out.txt').write_text('ok')\nassert Path('repro_out.txt').read_text() == 'ok'\n"
    assert validate_script(script) == []


def test_scrubbed_env_removes_secrets(tmp_path):
    base = {
        "PATH": "/usr/bin",
        "HOME": "/home/x",
        "GITHUB_TOKEN": "ghp_secret",
        "OPENAI_COMPATIBLE_API_KEY": "nvapi-secret",
        "NVIDIA_API_KEY": "nvapi-secret",
        "MY_PASSWORD": "hunter2",
        "SESSION_COOKIE": "abc",
        "OPENMINION_HOME": "/home/x/.om-home",
        "PYTHONPATH": "/somewhere",
        "LANG": "C.UTF-8",
    }
    env = scrubbed_env(tmp_path, base)
    for forbidden in (
        "GITHUB_TOKEN",
        "OPENAI_COMPATIBLE_API_KEY",
        "NVIDIA_API_KEY",
        "MY_PASSWORD",
        "SESSION_COOKIE",
        "PYTHONPATH",
    ):
        assert forbidden not in env
    assert env["LANG"] == "C.UTF-8"
    assert env["OPENMINION_HOME"] == str(tmp_path / "om-home")
    assert (tmp_path / "om-home").is_dir()


def _sandbox(tmp_path):
    return Sandbox(tmp_path / "sandboxes", tmp_path / "envs", python_override=sys.executable)


def test_python_override_skips_install(tmp_path):
    sandbox = _sandbox(tmp_path)
    assert sandbox.ensure_env("openminion", "0.1.27") == Path(sys.executable)
    assert sandbox.last_env_cached is True
    assert sandbox.env_dir_name("openminion", "0.1.27") == "openminion-0.1.27"


def test_run_script_captures_streams_and_exit(tmp_path):
    sandbox = _sandbox(tmp_path)
    script = "import sys\nprint('hello out')\nprint('hello err', file=sys.stderr)\nsys.exit(3)\n"
    log_path = tmp_path / "run.log"
    result = sandbox.run_script(
        sys.executable, tmp_path / "dir", script, timeout_s=20, log_path=log_path
    )
    assert result.exit_code == 3
    assert "hello out" in result.stdout
    assert "hello err" in result.stderr
    assert result.timed_out is False
    assert len(result.script_sha256) == 64
    assert result.duration_s > 0
    assert log_path.exists()
    assert "exit_code=3" in log_path.read_text(encoding="utf-8")
    assert (tmp_path / "dir" / "repro.py").read_text(encoding="utf-8") == script


def test_run_script_timeout(tmp_path):
    sandbox = _sandbox(tmp_path)
    script = "import time\ntime.sleep(5)\nprint('never')\n"
    result = sandbox.run_script(sys.executable, tmp_path / "dir", script, timeout_s=0.3)
    assert result.timed_out is True
    assert result.exit_code is None
    assert result.timed_out_after_s == 0.3
    assert result.duration_s < 4


def test_format_run_log_contains_markers(tmp_path):
    sandbox = _sandbox(tmp_path)
    result = sandbox.run_script(sys.executable, tmp_path / "dir", "print('x')\n", 10)
    text = format_run_log(result, python="py", sandbox_dir="cwd")
    assert "--- stdout ---" in text
    assert "--- stderr ---" in text
    assert "exit_code=0" in text


class _FailingSandbox(Sandbox):
    def ensure_env(self, package: str, version: str):
        raise SandboxError("simulated pip failure")


def test_ensure_env_failure_raises(tmp_path):
    sandbox = _FailingSandbox(tmp_path / "sb", tmp_path / "envs")
    with pytest.raises(SandboxError):
        sandbox.ensure_env("openminion", "0.1.27")
