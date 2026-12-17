"""agent: when the model provider fails, Agent.run must not report a completed turn.

The echo provider raises RuntimeError on every call. PASS: Agent.run raises ProviderError, or returns
run_state "failed". FAIL: run_state "completed" (the failure is passed off as an answer), or a raw
non-ProviderError exception escapes.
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

try:
    from openminion import ProviderError
except ImportError:
    na("openminion.ProviderError")
from openminion.modules.llm.providers.echo import adapter as echo


def broken(self, request, config):
    raise RuntimeError("upstream exploded")


echo.EchoProvider.complete = broken
try:
    with Agent(session_id="fwprobe") as agent:
        res = agent.run("hello", timeout_seconds=120)
except ProviderError as e:
    print(f"FIXED: provider failure raised ProviderError code={getattr(e, 'code', None)}")
    sys.exit(0)
except Exception as e:
    print(f"BUG: provider failure escaped as {type(e).__name__}: {str(e)[:150]}")
    sys.exit(1)
obs = f"run_state={res.run_state} error_code={res.metadata.get('error_code')} text={res.text[:120]!r}"
if res.run_state == "failed":
    print(f"FIXED: provider failure gives a failed run; {obs}")
    sys.exit(0)
print(f"BUG: provider failure reported as a normal turn; {obs}")
sys.exit(1)
