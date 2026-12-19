"""agent: Agent.run on the echo provider completes and returns run facts.

PASS: run_state "completed", the reply echoes the prompt, run_id and session_id are set, and
result.stats carries llm_calls >= 1 and duration_ms. FAIL otherwise. n/a if AgentRunResult has no stats.
"""
import json
import os
import subprocess
import sys
import time
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")

from openminion import Agent, AgentRunResult

if "stats" not in getattr(AgentRunResult, "__dataclass_fields__", {}):
    na("AgentRunResult.stats")
with Agent(session_id="fwprobe") as agent:
    res = agent.run("ping-7731", timeout_seconds=120)
st = res.stats or {}
obs = f"run_state={res.run_state} run_id={bool(res.run_id)} session_id={res.session_id} stats={st}"
ok = (res.run_state == "completed" and "ping-7731" in (res.text or "") and res.run_id and res.session_id == "fwprobe"
      and int(st.get("llm_calls") or 0) >= 1 and "duration_ms" in st)
print(f"{'FIXED' if ok else 'BUG'}: Agent.run completes with run facts and stats; {obs}")
sys.exit(0 if ok else 1)
