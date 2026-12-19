"""Repro 03: Agent(output_type=Model) against echo raises AgentOutputValidationError."""
import os, subprocess, sys, tempfile
from pydantic import BaseModel
from openminion import Agent, AgentOutputValidationError

class Verdict(BaseModel):
    safe: bool

with tempfile.TemporaryDirectory() as td:
    env = dict(os.environ, OPENMINION_HOME=td)
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True)
    cfg = os.path.join(td, ".openminion", "agents.json")
    try:
        with Agent(name="repro", instructions="Return Verdict.", config_path=cfg, output_type=Verdict, session_id="f03") as agent:
            agent.run("Say hello", session_id="f03", timeout_seconds=30)
    except AgentOutputValidationError as exc:
        print(f"RAISED {type(exc).__name__}: {str(exc)[:180]}")
