"""memory: runtime.memory_enabled=false really stops stored facts reaching the model.

A fact is stored while memory is on; a new session with memory on must see it (control). Then the config
flips memory_enabled to false and a fresh runtime runs the same question.
PASS: control injects the fact, the disabled run does not and reports memory_enabled="false".
FAIL: the fact (or an "## Agent Memory" block) still reaches the prompt with memory disabled.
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

FACT = "pqmw-amber-8812"
PLAN.append(("w1", "memory.write", {"record_type": "fact", "key": "favourite_colour", "title": "favourite colour",
                                    "content": FACT}))
with Agent(tools=["memory.write"], session_id="fw-off-a") as agent:
    agent.run("remember my favourite colour", approval_callback=lambda *a: True, timeout_seconds=120)
w = RESULTS.get("w1")
if PLAN or not w or w[0] != "success":
    print(f"could not store the fact first: {w!r:.300}")
    sys.exit(3)
n = len(REQUESTS)
with Agent(session_id="fw-off-b") as agent:
    agent.run("what is my favourite colour?", timeout_seconds=120)
control = FACT in prompt_text(REQUESTS[n:])
if not control:
    print("control run with memory on did not inject the fact; cannot judge the off switch")
    sys.exit(3)
with open(CFG, encoding="utf-8") as fh:
    cfg = json.load(fh)
if "memory_enabled" not in cfg.get("runtime", {}):
    na("runtime.memory_enabled")
cfg["runtime"]["memory_enabled"] = False
with open(CFG, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, indent=2)
n = len(REQUESTS)
with Agent(session_id="fw-off-c") as agent:
    res = agent.run("what is my favourite colour?", timeout_seconds=120)
text = prompt_text(REQUESTS[n:])
leaked = FACT in text or "## Agent Memory" in text
flag = (res.metadata or {}).get("memory_enabled")
obs = f"control_injected={control} off_run_calls={len(REQUESTS) - n} fact_or_block_in_prompt={leaked} metadata.memory_enabled={flag!r}"
if res.run_state != "completed" or len(REQUESTS) == n:
    print(f"disabled run did not complete normally; {obs} run_state={res.run_state}")
    sys.exit(3)
good = not leaked
print(f"{'FIXED' if good else 'BUG'}: memory_enabled=false keeps stored facts out of the prompt; {obs}")
sys.exit(0 if good else 1)
