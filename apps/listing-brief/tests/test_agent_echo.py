from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from openminion import Agent, tool

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "listings"
OPENMINION = os.environ.get("OPENMINION_BIN", "openminion")


def _stop_daemon(home: Path) -> None:
    pid_path = home / "data" / "state" / "openminiond.pid"
    if not pid_path.is_file():
        return
    raw = pid_path.read_text(encoding="utf-8").strip()
    if not raw.isdigit():
        return
    pid = int(raw)
    try:
        os.kill(pid, 15)
    except ProcessLookupError:
        return
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)


@pytest.fixture
def echo_home(tmp_path: Path):
    home = tmp_path / "om-home"
    data = home / "data"
    data.mkdir(parents=True)
    env = os.environ.copy()
    subprocess.run(
        [
            OPENMINION,
            "--home-root",
            str(home),
            "--data-root",
            str(data),
            "config",
            "init",
            "--provider",
            "echo",
            "--force",
        ],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    config = home / ".openminion" / "agents.json"
    assert config.is_file()
    try:
        yield config, home
    finally:
        _stop_daemon(home)


def test_echo_agent_honors_session_and_does_not_call_tools(echo_home):
    config, _home = echo_home

    @tool(min_scope="READ_ONLY", idempotent=True)
    def ping(name: str) -> str:
        """Return a short ping."""
        return f"pong:{name}"

    with Agent(
        instructions="Use ping and answer briefly.",
        tools=[ping],
        forced_tools=["ping"],
        session_id="listing-brief-echo",
        config_path=str(config),
    ) as agent:
        result = agent.run("Check ping for alpha", timeout_seconds=60)

    assert result.session_id == "listing-brief-echo"
    assert result.run_state == "completed"
    assert result.stats["tool_calls"] == 0
    assert "Check ping for alpha" in (result.text or "")


def test_echo_rejects_model_override(echo_home):
    config, _home = echo_home
    with pytest.raises(Exception) as caught:
        with Agent(
            instructions="Answer briefly.",
            session_id="listing-brief-override",
            config_path=str(config),
            model="echo:echo",
        ) as agent:
            agent.run("hello", timeout_seconds=30)
    assert "echo provider" in str(caught.value).lower()
