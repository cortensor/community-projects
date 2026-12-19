"""Repro 04: session_id is pinned to the first agent profile that uses it."""
import json, os, subprocess, sys, tempfile
from openminion import Agent

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg_path = os.path.join(td, ".openminion", "agents.json")
    data = json.load(open(cfg_path))
    data["default_agent"] = "openminion"
    data["agents"]["second"] = dict(data["agents"]["openminion"])
    json.dump(data, open(cfg_path, "w"))
    with Agent(name="a1", instructions="hi", config_path=cfg_path, agent_id="openminion", session_id="shared") as a1:
        a1.run("hello", session_id="shared", timeout_seconds=30)
    try:
        with Agent(name="a2", instructions="hi", config_path=cfg_path, agent_id="second", session_id="shared") as a2:
            a2.run("hello", session_id="shared", timeout_seconds=30)
    except Exception as exc:
        print(f"SESSION PINNED: {type(exc).__name__}: {exc}")
