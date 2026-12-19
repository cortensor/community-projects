"""Repro 02: forced_tools on echo returns tool_calls_count='0' (string) and never runs tool."""
import os, subprocess, sys, tempfile
from openminion import Agent, tool

called = []

@tool(min_scope="READ_ONLY", idempotent=True)
def ping_tool(note: str) -> dict:
    """Return a ping acknowledgement."""
    called.append(note)
    return {"pong": True, "note": note}

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    with Agent(name="repro", instructions="Call ping_tool.", config_path=cfg, tools=[ping_tool], forced_tools=["ping_tool"], session_id="f02") as agent:
        res = agent.run("Call ping_tool(note='hi')", session_id="f02", timeout_seconds=30)
        tc = (res.metadata or {}).get("tool_calls_count")
        print(f"echo tool_calls_count={tc!r} (type={type(tc).__name__}), python_called={bool(called)}")
