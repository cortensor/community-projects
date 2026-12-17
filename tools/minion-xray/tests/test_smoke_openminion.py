"""Offline smoke tests against the installed OpenMinion 0.1.x SDK."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from openminion import Agent, AgentRunResult, APIRuntime, tool
from openminion.api import TurnChunk, TurnResponse

from conftest import OpenMinionTestEnv


@tool(min_scope="READ_ONLY", idempotent=True)
def read_only_tool(relative_path: str) -> str:
    """Read a small UTF-8 text file and return its contents."""

    return f"read_only_tool saw {relative_path}"


def test_tmp_db_path_fixture_is_usable(tmp_db_path: Path) -> None:
    connection = sqlite3.connect(tmp_db_path)
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS smoke (id INTEGER PRIMARY KEY)")
        connection.commit()
    finally:
        connection.close()
    assert tmp_db_path.exists()


def test_agent_with_config_path_and_read_only_tool(
    isolated_openminion_env: OpenMinionTestEnv,
) -> None:
    assert read_only_tool("build.log") == "read_only_tool saw build.log"
    assert read_only_tool.tool_decl.name == "read_only_tool"  # type: ignore[attr-defined]

    with Agent(
        config_path=str(isolated_openminion_env.config_path),
        tools=[read_only_tool],
    ) as agent:
        result = agent.run("wp0 agent smoke")

    assert isinstance(result, AgentRunResult)
    assert "wp0 agent smoke" in result.text
    assert result.run_state == "completed"
    assert isolated_openminion_env.storage_path.exists()


def test_api_runtime_submit_turn_stream_and_close(
    isolated_openminion_env: OpenMinionTestEnv,
) -> None:
    runtime = APIRuntime.from_config_path(str(isolated_openminion_env.config_path))
    runtime_closed = False
    try:
        handle = runtime.submit_turn(
            payload={
                "message": "wp0 submitted turn smoke",
                "session_id": "wp0-smoke-session",
                "timeout_seconds": 30.0,
                "deliver": False,
            }
        )
        chunks: list[TurnChunk] = list(handle.stream())
        response: TurnResponse = handle.result(timeout_s=30.0)
        runtime.close()
        runtime_closed = True
    finally:
        if not runtime_closed:
            runtime.close()

    assert chunks, "expected at least one streamed turn chunk"
    sequences = [chunk.sequence for chunk in chunks]
    assert sequences == sorted(sequences)
    assert response.errors == []
    assert "wp0 submitted turn smoke" in response.final_text
    assert any(chunk.kind == "final_text" for chunk in chunks)
