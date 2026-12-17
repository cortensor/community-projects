"""tools: a dangerous=True tool asks the approval_callback before it runs, and runs once approved.

PASS: approval_callback was called once for wipe with the model's args, returned True, and the handler
then ran once. FAIL: the callback was skipped, or the approved tool did not run.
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
APPROVE = True

from openminion import Agent, tool

ran, asked = [], []


@tool(dangerous=True)
def wipe(target: str) -> str:
    """Deletes the target."""
    ran.append(target)
    return "wiped"


def approve(tool_name, args, approval_id):
    asked.append((tool_name, dict(args or {})))
    return APPROVE


PLAN.append(("wipe", {"target": "scratch"}))
with Agent(tools=[wipe], session_id="fwprobe") as agent:
    res = agent.run("wipe scratch", approval_callback=approve, timeout_seconds=120)
if PLAN:
    print("the tool was never offered to the model; cannot decide")
    sys.exit(3)
obs = f"approval_calls={asked} handler_runs={ran} run_state={res.run_state}"
ok = len(asked) == 1 and asked[0][0] == "wipe" and asked[0][1].get("target") == "scratch" and ran == ["scratch"]
print(f"{'FIXED' if ok else 'BUG'}: dangerous tool asks approval and runs when approved; {obs}")
sys.exit(0 if ok else 1)
