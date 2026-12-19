"""tasks: a task belongs to the agent that scheduled it; another agent profile cannot list, show or cancel it.

PASS: profile "beta" gets an empty task.list, and task.show / task.cancel on the owner's task_id are denied;
the owner still sees the task active afterwards. FAIL: beta can see or change the task.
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
blst = call("bl", "task.list", {}, agent_id="beta", sid="fw-task-beta")
bshow = call("bs", "task.show", {"task_id": tid}, agent_id="beta", sid="fw-task-beta")
bcancel = call("bc", "task.cancel", {"task_id": tid}, agent_id="beta", sid="fw-task-beta")
after = task_of(call("os", "task.show", {"task_id": tid}))
if blst[0] != "success":
    print(f"beta task.list failed outright: {blst!r:.300}")
    sys.exit(3)
seen = [t for t in (blst[1] or {}).get("tasks") or [] if (t.get("task_id") or t.get("id")) == tid]
obs = (f"beta_list_has_task={bool(seen)} beta_show={bshow[0]}/{(bshow[2] or {}).get('code')} "
       f"beta_cancel={bcancel[0]}/{(bcancel[2] or {}).get('code')} owner_state_after={after.get('lifecycle_state')!r}")
good = not seen and bshow[0] != "success" and bcancel[0] != "success" and after.get("lifecycle_state") == "active"
print(f"{'FIXED' if good else 'BUG'}: tasks are private to the scheduling agent; {obs}")
sys.exit(0 if good else 1)
