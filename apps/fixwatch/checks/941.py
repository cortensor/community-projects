"""#941 api: Agent.run() has no resume option, so a new Agent on an existing session_id always starts a new thread.

Accepted fix: PR #942 (merged to dev 2026-12-04, resume=True on Agent.run/run_stream); #1041 is docs only.
Acceptance: a resumed run continues the prior thread and earlier history reaches the model, while a
plain run stays fresh.
Bug signal: Agent.run() has no `resume` parameter, or resume=True from a second Agent lands on a new
thread / without the earlier exchange in the model request.
Fixed: resume=True (second Agent, echo provider) lands on the first run's thread_id and its provider
request carries the first message; a third Agent with no resume gets a different thread_id (control,
else exit 3: an "always reuse" change is not this fix).
Not checked: run_stream, explicit thread_id precedence, approval callbacks.
Source: reporter's snippet adapted (echo provider instead of a live model, requests recorded in-process).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import inspect
import subprocess
from pathlib import Path

from openminion import Agent
from openminion.modules.llm.providers.echo import adapter as echo

if "resume" not in inspect.signature(Agent.run).parameters:
    print("BUG: Agent.run() has no resume parameter")
    sys.exit(1)

p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = (Path(".openminion") / "agents.json").resolve()
if not cfg.exists():
    print(f"config init failed rc={p.returncode}: {(p.stdout + p.stderr)[-200:]}")
    sys.exit(3)

_orig = echo.EchoProvider.complete
requests = []


def recording_complete(self, request, config):
    requests.append(repr(request))
    return _orig(self, request, config)


echo.EchoProvider.complete = recording_complete

with Agent(config_path=str(cfg)) as a:
    r1 = a.run("Remember: the staging database is orchid_staging.", session_id="demo")
n1 = len(requests)
with Agent(config_path=str(cfg)) as b:
    r2 = b.run("What is the staging database named?", session_id="demo", resume=True)
history_sent = any("orchid_staging" in req for req in requests[n1:])
with Agent(config_path=str(cfg)) as c:
    r3 = c.run("What is the staging database named?", session_id="demo")

if not r1.thread_id or not requests[n1:]:
    print(f"unexpected: no thread id / provider not called (thread={r1.thread_id}, requests={len(requests)})")
    sys.exit(3)
if r3.thread_id == r1.thread_id:
    print(f"unexpected: plain run without resume reused thread {r3.thread_id}")
    sys.exit(3)
if r1.thread_id == r2.thread_id and history_sent:
    print(f"FIXED: resume=True continued thread {r2.thread_id} with earlier history; plain run got {r3.thread_id}")
    sys.exit(0)
print(f"BUG: resume=True thread {r2.thread_id} (first {r1.thread_id}), earlier history sent={history_sent}")
sys.exit(1)
