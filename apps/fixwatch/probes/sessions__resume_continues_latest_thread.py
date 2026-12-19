"""sessions: Agent.run(resume=True) continues the session's latest thread (CLI --resume parity).

Run 1 says "alpha-6172"; run 2 passes resume=True and no thread_id. PASS: run 2 is on run 1's thread
and sees "alpha-6172". FAIL otherwise. n/a if Agent.run has no resume parameter.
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

REQUESTS = []
_orig = echo.EchoProvider.complete


def spy(self, request, config):
    REQUESTS.append(" ".join(str(getattr(m, "content", "")) for m in request.messages))
    return _orig(self, request, config)


echo.EchoProvider.complete = spy


def saw(marker, since):
    return any(marker in r for r in REQUESTS[since:])

import inspect

if "resume" not in inspect.signature(Agent.run).parameters:
    na("Agent.run(resume=...)")
with Agent(session_id="fwprobe") as agent:
    r1 = agent.run("remember alpha-6172", timeout_seconds=120)
    mark = len(REQUESTS)
    r2 = agent.run("what did I say?", resume=True, timeout_seconds=120)
obs = f"thread1={r1.thread_id} thread2={r2.thread_id} history_seen={saw('alpha-6172', mark)}"
ok = bool(r1.thread_id) and r2.thread_id == r1.thread_id and saw("alpha-6172", mark)
print(f"{'FIXED' if ok else 'BUG'}: resume=True continues the latest thread; {obs}")
sys.exit(0 if ok else 1)
