"""Repro 07: result.metadata['model'] reports 'brain-orchestrator' instead of configured model."""
import os, subprocess, sys, tempfile
from openminion import Agent

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    with Agent(name="repro", instructions="hi", config_path=cfg, session_id="f07") as agent:
        res = agent.run("ping", session_id="f07", timeout_seconds=30)
        print(f"result.metadata['model']={(res.metadata or {}).get('model')!r}")
