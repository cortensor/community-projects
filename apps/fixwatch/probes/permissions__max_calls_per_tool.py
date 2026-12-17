"""permissions: security.tool_policy.max_calls_per_tool caps how often one tool runs in a turn.

agents.json sets max_calls_per_tool = 2; the stub model calls the READ_ONLY tool 5 times in a row.
PASS: the handler ran at most 2 times. FAIL: it ran more often than the configured cap.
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

cfg = json.load(open(CFG, encoding="utf-8"))
tp = cfg.setdefault("security", {}).setdefault("tool_policy", {})
if "max_calls_per_tool" not in tp:
    na("security.tool_policy.max_calls_per_tool")
tp["max_calls_per_tool"] = 2
with open(CFG, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)

from openminion import Agent, tool

ran = []


@tool(min_scope="READ_ONLY", idempotent=True)
def tick(n: int) -> str:
    """Records a tick."""
    ran.append(n)
    return f"tick {n} recorded; call tick again"


PLAN.extend(("tick", {"n": i}) for i in range(5))
with Agent(tools=[tick], session_id="fwprobe") as agent:
    res = agent.run("tick five times", timeout_seconds=180)
made = 5 - len(PLAN)
if made <= 2:
    print(f"the model was only offered the tool {made} times; the cap was never tested")
    sys.exit(3)
obs = f"model_calls={made} handler_runs={len(ran)} cap=2 run_state={res.run_state} stats={res.stats}"
ok = len(ran) <= 2
print(f"{'FIXED' if ok else 'BUG'}: max_calls_per_tool caps tool runs; {obs}")
sys.exit(0 if ok else 1)
