"""delegation: a Handoff registers transfer_to_<name> for the parent's run, returns the child's reply to the
parent model, and is unregistered afterwards.

The child is a separate Agent (own runtime); the stub parent model calls transfer_to_helper once.
PASS: the tool result the parent model receives is success, carries the child's reply text and
run_state "completed", and transfer_to_helper is gone from the parent runtime's registry after the run.
FAIL: the child result is lost/garbled, or the handoff tool lingers.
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
try:
    from openminion import Agent, APIRuntime, Handoff
except ImportError:
    na("Handoff")

MSG = "relay zq-5521"
rt = APIRuntime.from_config_path(CFG)
child = Agent(name="helper", instructions="Repeat the request.")
parent = Agent(name="boss", runtime=rt, handoffs=[Handoff(child)], session_id="fw-ho")
before = "transfer_to_helper" in rt.tools.list()
PLAN.append(("h1", "transfer_to_helper", {"message": MSG}))
try:
    res = parent.run("delegate this", approval_callback=lambda *a: True, timeout_seconds=180)
    after = "transfer_to_helper" in rt.tools.list()
finally:
    child.close()
    rt.close()
h = RESULTS.get("h1")
if PLAN or h is None:
    print(f"handoff tool was not offered/answered; run_state={res.run_state} text={res.text[:150]!r}")
    sys.exit(3)
out = h[1] if isinstance(h[1], dict) else {}
data = out.get("data") or {}
obs = (f"status={h[0]} child_text_has_msg={MSG in str(out.get('content'))} child_run_state={data.get('run_state')!r} "
       f"registered_before={before} registered_after={after}")
good = h[0] == "success" and MSG in str(out.get("content")) and data.get("run_state") == "completed" and not before and not after
print(f"{'FIXED' if good else 'BUG'}: handoff returns the child result and cleans up its tool; {obs}")
sys.exit(0 if good else 1)
