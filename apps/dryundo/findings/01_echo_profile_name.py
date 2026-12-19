"""Repro 01: config init --provider echo creates profile 'openminion', not 'echo'."""
import os, subprocess, sys, tempfile
from openminion import Agent

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    try:
        Agent(name="repro", instructions="hi", config_path=cfg, agent_id="echo")
    except Exception as exc:
        print(f"EXPECTED PROFILE MISMATCH: {type(exc).__name__}: {exc}")
