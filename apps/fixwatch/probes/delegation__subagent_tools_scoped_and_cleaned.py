"""delegation: subagent(parent, tools=[...]) runs on the parent's runtime with only its own tools, returns the
tool result, and leaves no tool behind.

PASS: the child model is offered lookup_code but not the parent's parent_only tool, the handler runs once and
its result reaches the child model, lookup_code is unregistered afterwards, child.close() does not close the
shared runtime (the parent can still run). FAIL: tool leak/missing result/runtime closed by the child.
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
    from openminion import Agent, APIRuntime, subagent, tool
except ImportError:
    na("subagent")

calls = []


@tool(idempotent=True, min_scope="READ_ONLY")
def lookup_code(key: str) -> str:
    """Look up a code."""
    calls.append(key)
    return f"code-for-{key}"


@tool(idempotent=True, min_scope="READ_ONLY")
def parent_only(x: str) -> str:
    """Parent-only tool."""
    return "p"


rt = APIRuntime.from_config_path(CFG)
try:
    parent = Agent(name="boss", runtime=rt, tools=[parent_only], session_id="fw-sub-p")
    child = subagent(parent, name="helper", tools=[lookup_code], timeout_seconds=120)
    PLAN.append(("c1", "lookup_code", {"key": "k7"}))
    n = len(REQUESTS)
    cres = child.run("look up k7", approval_callback=lambda *a: True, timeout_seconds=120)
    offered = set()
    for r in REQUESTS[n:]:
        offered |= {getattr(t, "name", None) for t in (r.tools or [])}
    lingering = "lookup_code" in rt.tools.list()
    child.close()
    pres = parent.run("hello", timeout_seconds=120)
finally:
    rt.close()
c = RESULTS.get("c1")
if PLAN or c is None:
    print(f"child tool was not offered/answered; offered={sorted(x for x in offered if x)}")
    sys.exit(3)
obs = (f"offered_child={sorted(x for x in offered if x and x != 'submit_output')} handler_calls={calls} "
       f"result={c[0]}/{str(c[1])[:40]} lingering_after={lingering} child_run={cres.run_state} parent_after_close={pres.run_state}")
good = ("lookup_code" in offered and "parent_only" not in offered and calls == ["k7"] and c[0] == "success"
        and "code-for-k7" in str(c[1]) and not lingering and pres.run_state == "completed")
print(f"{'FIXED' if good else 'BUG'}: subagent tools are scoped to the child and cleaned up; {obs}")
sys.exit(0 if good else 1)
