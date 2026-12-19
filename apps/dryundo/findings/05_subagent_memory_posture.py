"""Repro 05: subagent(memory_posture=...) raises ValueError in openminion 0.1.27."""
import os, subprocess, sys, tempfile
from openminion import Agent, subagent

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    with Agent(name="parent", instructions="hi", config_path=cfg, session_id="f05") as parent:
        try:
            subagent(parent, name="child", instructions="hi", memory_posture="read_only_bounded")
        except ValueError as exc:
            print(f"BROKEN IN 0.1.27: {type(exc).__name__}: {exc}")
