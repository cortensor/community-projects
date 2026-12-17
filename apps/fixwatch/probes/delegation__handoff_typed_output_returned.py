"""delegation: a Handoff to a child with a pydantic output_type hands the typed result back to the parent.

The child (own runtime, output_type=Out) answers '{"code": "zz-981"}'. PASS: the parent's tool result is
success with data.output == {"code": "zz-981"} and the parent run completes. FAIL: the parent turn dies on
serialising the child's model object (e.g. "Object of type Out is not JSON serializable").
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
from pydantic import BaseModel


class Out(BaseModel):
    code: str


rt = APIRuntime.from_config_path(CFG)
child = Agent(name="helper", instructions="Return JSON.", output_type=Out)
parent = Agent(name="boss", runtime=rt, handoffs=[Handoff(child)], session_id="fw-ho-typed")
PLAN.append(("h1", "transfer_to_helper", {"message": '{"code": "zz-981"}'}))
try:
    res = parent.run("delegate this", approval_callback=lambda *a: True, timeout_seconds=180)
finally:
    child.close()
    rt.close()
if PLAN:
    print("handoff tool was never offered to the parent model")
    sys.exit(3)
h = RESULTS.get("h1")
text = str(res.text or "")
out = (h[1] or {}) if h and isinstance(h[1], dict) else {}
obs = f"parent_run_state={res.run_state} tool_status={h[0] if h else None} data.output={(out.get('data') or {}).get('output')!r} text={text[:90]!r}"
if h and h[0] == "success" and (out.get("data") or {}).get("output") == {"code": "zz-981"} and res.run_state == "completed":
    print(f"FIXED: typed child output reaches the parent as JSON; {obs}")
    sys.exit(0)
if "serializ" in text.lower() or res.run_state == "failed" or (h and h[0] != "success"):
    print(f"BUG: typed handoff result breaks the parent turn; {obs}")
    sys.exit(1)
print(f"unexpected: {obs}")
sys.exit(3)
