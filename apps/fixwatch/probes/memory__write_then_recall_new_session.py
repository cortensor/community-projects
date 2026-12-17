"""memory: a fact stored with memory.write in one session is found by memory.search and injected into the
prompt of a later session (new Agent, same agent profile).

PASS: memory.write succeeds, memory.search from session 2 returns the record with the stored content, and
the fact appears in the session-3 prompt before any tool runs. FAIL: write ok but search misses it or the
fact is never injected.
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

FACT = "zxqv-teal-4417"
ok = lambda *a: True  # noqa: E731
PLAN.append(("w1", "memory.write", {"record_type": "fact", "key": "favourite_colour", "title": "favourite colour",
                                    "content": FACT}))
with Agent(tools=["memory.write"], session_id="fw-mem-a") as agent:
    agent.run("remember my favourite colour", approval_callback=ok, timeout_seconds=120)
PLAN.append(("r1", "memory.search", {"query": FACT}))
with Agent(tools=["memory.search"], session_id="fw-mem-b") as agent:
    agent.run("what did I tell you?", approval_callback=ok, timeout_seconds=120)
n = len(REQUESTS)
with Agent(session_id="fw-mem-c") as agent:
    agent.run("what is my favourite colour?", timeout_seconds=120)
injected = FACT in prompt_text(REQUESTS[n:])
w, r = RESULTS.get("w1"), RESULTS.get("r1")
if PLAN or w is None or r is None:
    print(f"scripted memory calls were not all offered/answered; write={w!r:.200} search={r!r:.200}")
    sys.exit(3)
if w[0] != "success":
    print(f"memory.write itself failed ({w!r:.300}); cannot test recall")
    sys.exit(3)
records = ((r[1] or {}).get("data") or {}).get("records") or [] if r[0] == "success" else []
found = any(FACT in json.dumps(rec.get("content"), default=str) for rec in records)
obs = f"search_status={r[0]} search_hits={len(records)} found={found} injected_next_session={injected}"
good = found and injected
print(f"{'FIXED' if good else 'BUG'}: memory.write -> memory.search + prompt injection in a new session; {obs}")
sys.exit(0 if good else 1)
