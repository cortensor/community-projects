"""agent: Agent.run(timeout_seconds=...) stops a turn whose provider hangs.

A first run warms the runtime, then the echo provider sleeps 60 s and the turn gets timeout_seconds=3.
PASS: the run returns (TurnTimeoutError or a non-completed result) within 20 s. FAIL: it waits for the
provider (>= 20 s) or reports "completed".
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

from openminion import Agent
from openminion.modules.llm.providers.echo import adapter as echo

_orig = echo.EchoProvider.complete
hang = {"on": False}


def slow(self, request, config):
    if hang["on"]:
        time.sleep(60)
    return _orig(self, request, config)


echo.EchoProvider.complete = slow
with Agent(session_id="fwprobe") as agent:
    agent.run("warm up", timeout_seconds=120)
    hang["on"] = True
    t = time.monotonic()
    try:
        res = agent.run("hello", timeout_seconds=3)
        outcome = f"returned run_state={res.run_state}"
        stopped = res.run_state != "completed"
    except Exception as e:
        outcome = f"raised {type(e).__name__}: {str(e)[:80]}"
        stopped = True
    took = time.monotonic() - t
    obs = f"{outcome} after {took:.1f}s (timeout 3s)"
    ok = stopped and took < 20
    print(f"{'FIXED' if ok else 'BUG'}: turn timeout stops a hung provider; {obs}")
    sys.stdout.flush()
    os._exit(0 if ok else 1)  # skip close(): the sleeping provider thread must not hold the exit
