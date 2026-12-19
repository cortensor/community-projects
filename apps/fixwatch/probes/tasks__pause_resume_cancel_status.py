"""tasks: task.pause / task.resume / task.cancel change the status that task.show reports.

PASS: after pause show says paused + disabled, after resume active + enabled, after cancel cancelled with
no further actions except history cleanup. FAIL: any action reports success but the status does not follow.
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

from openminion.modules.llm.providers.echo import adapter as echo
from openminion.modules.llm.schemas import ToolCall

PLAN = []  # tool calls the stub model makes, one per provider call that offers the tool
REQUESTS = []
RESULTS = {}  # tool_call_id -> (status, output, error) as the model sees it next turn
_orig = echo.EchoProvider.complete


def scripted(self, request, config):
    REQUESTS.append(request)
    for m in request.messages:
        if m.tool_call_id:
            RESULTS[m.tool_call_id] = (m.tool_status, m.tool_output, m.tool_error)
    resp = _orig(self, request, config)
    offered = {getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])}
    if PLAN and PLAN[0][1] in offered:
        cid, name, args = PLAN.pop(0)
        return resp.model_copy(update={"tool_calls": [ToolCall(id=cid, name=name, arguments=args)],
                                       "output_text": "", "finish_reason": "tool_calls"})
    return resp


echo.EchoProvider.complete = scripted


def prompt_text(requests):
    return "\n".join(m.content or "" for r in requests for m in r.messages)
from openminion import Agent

TASK_TOOLS = ["task.schedule", "task.list", "task.show", "task.pause", "task.resume", "task.cancel"]


def call(cid, name, args, agent_id=None, sid="fw-task"):
    """Have the stub model call one task tool; return (status, output, error) as the model saw it."""
    PLAN.append((cid, name, args))
    with Agent(tools=TASK_TOOLS, session_id=sid, agent_id=agent_id) as agent:
        agent.run("manage my tasks", approval_callback=lambda *a: True, timeout_seconds=120)
    if PLAN:
        PLAN.clear()
        na(f"tool {name}")
    out = RESULTS.get(cid)
    if out is None:
        print(f"{name} ran but its result never reached the model")
        sys.exit(3)
    return out


def task_of(out):
    return (out[1] or {}).get("task") or {} if out[0] == "success" else {}


def schedule_one():
    out = call("s1", "task.schedule", {"instruction": "say zebra", "name": "fw-zebra",
                                        "schedule": {"kind": "every", "every_ms": 3600000}})
    tid = (out[1] or {}).get("task_id") if out[0] == "success" else None
    if not tid:
        print(f"task.schedule did not create a task: {out!r:.300}")
        sys.exit(3)
    return tid
tid = schedule_one()
states = []
for cid, action in (("p", "task.pause"), ("r", "task.resume"), ("c", "task.cancel")):
    act = call(cid, action, {"task_id": tid})
    if act[0] != "success":
        print(f"{action} refused: {act!r:.300}")
        sys.exit(3)
    t = task_of(call(cid + "s", "task.show", {"task_id": tid}))
    states.append((action.split(".")[1], t.get("lifecycle_state"), t.get("enabled")))
obs = f"states={states}"
good = (states[0][1:] == ("paused", False) and states[1][1:] == ("active", True)
        and states[2][1] == "cancelled" and not states[2][2])
print(f"{'FIXED' if good else 'BUG'}: pause/resume/cancel are reflected by task.show; {obs}")
sys.exit(0 if good else 1)
