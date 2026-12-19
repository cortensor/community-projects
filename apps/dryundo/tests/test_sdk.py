"""Behaviours checked against the installed openminion package."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dryundo.agents import ReviewDecision
from dryundo.tools import apply_migration, bind_services, inspect_schema, reset_services


def test_package_version_and_tool_scopes():
    import openminion

    assert openminion.__version__ == "0.1.27"
    assert inspect_schema.tool_decl.min_scope == "READ_ONLY"
    assert inspect_schema.tool_decl.idempotent is True
    assert apply_migration.tool_decl.min_scope is None
    assert apply_migration.tool_decl.dangerous is True


def test_handoff_name_and_explicit_name_replaces_prefix():
    from openminion import Agent, Handoff

    reviewer = Agent(name="reviewer", instructions="Review the verdict.")
    assert Handoff(target=reviewer).resolved_name() == "transfer_to_reviewer"
    assert Handoff(target=reviewer, name="reviewer").resolved_name() == "reviewer"
    ReviewDecision(approve_recommendation=False, reason="checksum mismatch")


def test_apply_tool_refuses_without_a_grant(tmp_path: Path):
    from dryundo.service import Service, grant_apply

    service = Service(
        tmp_path / "ws",
        echo=False,
        mode={"mode": "replay", "provider": "echo", "live_ready": False},
    )
    project = service.create_project([])
    report = service.run_dry(project["project_id"], fixture_id="f01-add-column", up_sql=None, down_sql=None)
    token = bind_services(service)
    try:
        refused = apply_migration(project["project_id"], report["migration_id"])
        assert refused["ok"] is False
        grant_apply(project["project_id"], report["migration_id"])
        applied = apply_migration(project["project_id"], report["migration_id"])
        assert applied["ok"] is True
        assert applied["file_changed"] is True
    finally:
        reset_services(token)


def _echo_home(tmp_path: Path) -> Path:
    home = tmp_path / "omhome"
    env = dict(**{key: value for key, value in __import__("os").environ.items()})
    env["OPENMINION_HOME"] = str(home)
    completed = subprocess.run(
        [sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    config = home / ".openminion" / "agents.json"
    if not config.is_file():
        pytest.fail(completed.stderr or completed.stdout or "config init failed")
    return config


def test_echo_forced_tool_makes_no_call_and_session_is_pinned(tmp_path: Path):
    from openminion import Agent, tool

    calls = {"n": 0}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def ping_tool(word: str) -> dict:
        """Return the word."""
        calls["n"] += 1
        return {"word": word}

    config = _echo_home(tmp_path)
    with Agent(
        name="echo-probe",
        instructions="Call ping_tool.",
        tools=[ping_tool],
        forced_tools=["ping_tool"],
        config_path=str(config),
        session_id="dryundo-echo-probe",
    ) as agent:
        result = agent.run("Call ping_tool with word=hi", timeout_seconds=30)
    assert calls["n"] == 0
    assert result.metadata.get("tool_calls_count") in {"0", 0}
    assert result.metadata.get("provider") == "echo"
    assert result.text.startswith("openminion:")
    assert result.session_id == "dryundo-echo-probe"
    assert result.run_id
    assert result.thread_id


def test_echo_structured_output_raises(tmp_path: Path):
    from openminion import Agent, AgentOutputValidationError
    from pydantic import BaseModel

    class Verdict(BaseModel):
        migration_id: str
        summary: str

    config = _echo_home(tmp_path / "json")
    with Agent(
        instructions="Return JSON",
        output_type=Verdict,
        config_path=str(config),
        session_id="dryundo-echo-json",
    ) as agent:
        with pytest.raises(AgentOutputValidationError) as caught:
            agent.run("Say hello", timeout_seconds=30)
    assert "Verdict" in str(caught.value)
    assert caught.value.raw_text.startswith("openminion:")


def test_session_is_bound_to_the_agent_profile(tmp_path: Path):
    from openminion import Agent

    config = _echo_home(tmp_path / "bind")
    payload = json.loads(config.read_text(encoding="utf-8"))
    payload["default_agent"] = "openminion"
    payload["agents"]["groq"] = {
        "default_channel": "console",
        "name": "groq",
        "provider": "echo",
        "role": "",
        "system_prompt": "",
        "thinking": "",
    }
    config.write_text(json.dumps(payload), encoding="utf-8")
    with Agent(config_path=str(config), agent_id="openminion", session_id="shared-sess") as agent:
        agent.run("one", timeout_seconds=30)
    with pytest.raises(Exception) as caught:
        with Agent(config_path=str(config), agent_id="groq", session_id="shared-sess") as agent:
            agent.run("two", timeout_seconds=30)
    assert "belongs to agent" in str(caught.value)
    assert "openminion" in str(caught.value)


def test_subagent_rejects_memory_posture(tmp_path: Path):
    from openminion import Agent, subagent

    config = _echo_home(tmp_path / "sub")
    with Agent(
        name="coord",
        instructions="parent",
        tools=[inspect_schema],
        config_path=str(config),
        session_id="dryundo-parent",
    ) as parent:
        with pytest.raises(ValueError, match="not bound in v1"):
            subagent(parent, name="rollback-author", instructions="draft", memory_posture="read")
