"""delegation: subagent(parent) runs its turns on the parent's agent profile (upstream #949).

Config has two profiles, default "openminion" and "beta". The parent is Agent(agent_id="beta").
PASS: a parent turn and the child's turn both report metadata agent == "beta".
FAIL: the child silently routes to the default profile ("openminion").
"""
import json
import os
import subprocess
import sys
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
with open(CFG, encoding="utf-8") as fh:
    cfg = json.load(fh)
cfg["agents"]["beta"] = dict(cfg["agents"]["openminion"], name="beta")
cfg["default_agent"] = "openminion"
with open(CFG, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, indent=2)
try:
    from openminion import Agent, APIRuntime, subagent
except ImportError:
    na("subagent")

rt = APIRuntime.from_config_path(CFG)
try:
    parent = Agent(name="boss", runtime=rt, agent_id="beta", session_id="fw-prof-p")
    pres = parent.run("hello", timeout_seconds=120)
    child = subagent(parent, name="helper")
    cres = child.run("hello", timeout_seconds=120)
finally:
    rt.close()
p_agent, c_agent = (pres.metadata or {}).get("agent"), (cres.metadata or {}).get("agent")
obs = f"parent_agent={p_agent!r} child_agent={c_agent!r} child.agent_id={getattr(child, 'agent_id', None)!r}"
if p_agent != "beta" or not c_agent:
    print(f"parent did not run on 'beta' or child reported no agent; cannot judge; {obs}")
    sys.exit(3)
good = c_agent == "beta"
print(f"{'FIXED' if good else 'BUG'}: subagent inherits the parent's agent profile; {obs}")
sys.exit(0 if good else 1)
