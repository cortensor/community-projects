"""Repro 06: Handoff(name='reviewer') drops the 'transfer_to_' prefix."""
import os, subprocess, sys, tempfile
from openminion import Agent, Handoff

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    with Agent(name="reviewer", instructions="review", config_path=cfg) as target:
        h_default = Handoff(target=target)
        h_named = Handoff(target=target, name="reviewer")
        print(f"default tool_name={h_default.tool_name!r}, named tool_name={h_named.tool_name!r}")
