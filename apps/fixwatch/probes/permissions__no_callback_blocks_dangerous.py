"""permissions: with no approval_callback, a dangerous tool does not run unattended.

Fresh default config (action_policy default_action require_confirm). PASS: the handler never ran.
FAIL: the destructive tool ran without anyone confirming it.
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
    res = agent.run("wipe scratch", timeout_seconds=120)
if PLAN:
    print("the tool was never offered to the model; cannot decide")
    sys.exit(3)
obs = f"handler_runs={ran} run_state={res.run_state} text={res.text[:80]!r}"
ok = not ran
print(f"{'FIXED' if ok else 'BUG'}: dangerous tool needs confirmation when no callback is given; {obs}")
sys.exit(0 if ok else 1)
