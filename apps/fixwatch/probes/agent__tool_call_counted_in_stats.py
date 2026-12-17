"""agent: a tool call made during Agent.run shows up in result.stats.

The stub model calls a READ_ONLY @tool once. PASS: the handler ran once and stats["tool_calls"] == 1.
FAIL: the handler ran once but stats does not count it (or the handler did not run).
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

from openminion import Agent, AgentRunResult, tool

if "stats" not in getattr(AgentRunResult, "__dataclass_fields__", {}):
    na("AgentRunResult.stats")
ran = []


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup(key: str) -> str:
    """Looks up a key."""
    ran.append(key)
    return f"value-of-{key}"


PLAN.append(("lookup", {"key": "k1"}))
with Agent(tools=[lookup], session_id="fwprobe") as agent:
    res = agent.run("look up k1", timeout_seconds=120)
if PLAN:
    print("the tool was never offered to the model; cannot decide")
    sys.exit(3)
st = res.stats or {}
obs = f"handler_runs={len(ran)} stats.tool_calls={st.get('tool_calls')} run_state={res.run_state}"
ok = len(ran) == 1 and st.get("tool_calls") == 1
print(f"{'FIXED' if ok else 'BUG'}: tool call counted in result.stats; {obs}")
sys.exit(0 if ok else 1)
