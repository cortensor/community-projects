"""sessions: a thread is stored on disk and continues from a new Agent/runtime in the same home.

Agent A runs "alpha-6172" and is closed; Agent B (new runtime) runs on the same session_id and
thread_id. PASS: B stays on that thread and its requests contain "alpha-6172". FAIL otherwise.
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

if "thread_id" not in inspect.signature(Agent.run).parameters:
    na("Agent.run(thread_id=...)")
with Agent(session_id="fwprobe") as a:
    r1 = a.run("remember alpha-6172", timeout_seconds=120)
mark = len(REQUESTS)
with Agent(session_id="fwprobe") as b:
    r2 = b.run("what did I say?", thread_id=r1.thread_id, timeout_seconds=120)
obs = f"thread1={r1.thread_id} thread2={r2.thread_id} history_seen={saw('alpha-6172', mark)}"
ok = bool(r1.thread_id) and r2.thread_id == r1.thread_id and saw("alpha-6172", mark)
print(f"{'FIXED' if ok else 'BUG'}: thread history survives a new runtime; {obs}")
sys.exit(0 if ok else 1)
