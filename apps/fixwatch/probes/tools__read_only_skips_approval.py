"""tools: a min_scope="READ_ONLY" tool runs without asking the approval_callback.

PASS: the handler ran once and approval_callback was never called. FAIL: approval was requested for
a read, or the tool did not run.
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

from openminion.modules.llm.providers.echo import adapter as echo
from openminion.modules.llm.schemas import ToolCall

PLAN = []  # tool calls the stub model makes, one per provider call that offers the tool
REQUESTS = []
_orig = echo.EchoProvider.complete


def scripted(self, request, config):
    REQUESTS.append(request)
    resp = _orig(self, request, config)
    offered = {getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])}
    if PLAN and PLAN[0][0] in offered:
        name, args = PLAN.pop(0)
        return resp.model_copy(update={"tool_calls": [ToolCall(id=f"c{len(REQUESTS)}", name=name, arguments=args)],
                                       "output_text": "", "finish_reason": "tool_calls"})
    return resp


echo.EchoProvider.complete = scripted

from openminion import Agent, tool

ran, asked = [], []


@tool(min_scope="READ_ONLY", idempotent=True)
def peek(path: str) -> str:
    """Reads a path."""
    ran.append(path)
    return "contents"


def approve(tool_name, args, approval_id):
    asked.append(tool_name)
    return True


PLAN.append(("peek", {"path": "notes.txt"}))
with Agent(tools=[peek], session_id="fwprobe") as agent:
    res = agent.run("read notes.txt", approval_callback=approve, timeout_seconds=120)
if PLAN:
    print("the tool was never offered to the model; cannot decide")
    sys.exit(3)
obs = f"handler_runs={ran} approval_calls={asked} run_state={res.run_state}"
ok = ran == ["notes.txt"] and not asked
print(f"{'FIXED' if ok else 'BUG'}: READ_ONLY tool runs without approval; {obs}")
sys.exit(0 if ok else 1)
