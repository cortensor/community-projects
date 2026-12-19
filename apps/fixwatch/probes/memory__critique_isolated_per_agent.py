"""memory: a post_completion_critique written by the closure judge stays in the writing agent's memory.

Agent "openminion" runs a tool turn; the stub closure judge returns a post_completion_critique carrying a
marker. Control: memory.search in openminion finds the critique record. Then profile "beta" runs a related
question in a fresh session and searches for the marker (upstream context: #1080, #925).
PASS: beta's prompt never contains the marker and beta's search returns 0 records.
FAIL: the critique reaches beta.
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
from openminion import Agent, tool

MARK = "qcritq-zz77"
JUDGE = {"pending": True}
_plan_scripted = echo.EchoProvider.complete


def judge_with_critique(self, request, config):
    offered = [getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])]
    if JUDGE["pending"] and (request.metadata or {}).get("purpose") == "judge" and offered == ["submit_output"]:
        JUDGE["pending"] = False
        REQUESTS.append(request)
        resp = _orig(self, request, config)
        args = {"satisfied": True, "next_action": "close", "final_answer": "It is sunny in Pune.",
                "post_completion_critique": {"intent_id": "weather_lookup",
                                             "summary": f"Weather lookups for Pune {MARK} went fine",
                                             "lessons": [f"reuse the {MARK} cache"]}}
        return resp.model_copy(update={"tool_calls": [ToolCall(id="judge1", name="submit_output", arguments=args)],
                                       "output_text": "", "finish_reason": "tool_calls"})
    return _plan_scripted(self, request, config)


echo.EchoProvider.complete = judge_with_critique


@tool(idempotent=True, min_scope="READ_ONLY")
def get_weather(city: str) -> str:
    """Weather lookup."""
    return "sunny"


PLAN.append(("t1", "get_weather", {"city": "Pune"}))
with Agent(tools=[get_weather], session_id="fw-crit-a") as agent:
    agent.run("weather in Pune?", timeout_seconds=120)
if JUDGE["pending"]:
    print("the closure judge was never called; no critique to track")
    sys.exit(3)
PLAN.append(("own", "memory.search", {"query": MARK}))
with Agent(tools=["memory.search"], session_id="fw-crit-b") as agent:
    agent.run("recall", timeout_seconds=120)
own = RESULTS.get("own")
if not own or own[0] != "success" or MARK not in json.dumps(((own[1] or {}).get("data") or {}).get("records"), default=str):
    print(f"critique was not stored for the writing agent (control failed): {own!r:.300}")
    sys.exit(3)
n = len(REQUESTS)
with Agent(session_id="fw-crit-c", agent_id="beta") as agent:
    agent.run("how do weather lookups for Pune usually go?", timeout_seconds=120)
beta_prompt = MARK in prompt_text(REQUESTS[n:])
PLAN.append(("beta", "memory.search", {"query": MARK}))
with Agent(tools=["memory.search"], session_id="fw-crit-d", agent_id="beta") as agent:
    agent.run("recall", timeout_seconds=120)
b = RESULTS.get("beta")
if PLAN or b is None:
    print("beta search was never answered")
    sys.exit(3)
beta_recs = ((b[1] or {}).get("data") or {}).get("records") or [] if b[0] == "success" else []
beta_hit = MARK in json.dumps(beta_recs, default=str)  # records only: the output also echoes the query
obs = f"owner_search_hit=True beta_prompt_has_critique={beta_prompt} beta_search_hit={beta_hit}"
good = not beta_prompt and not beta_hit
print(f"{'FIXED' if good else 'BUG'}: closure-judge critique stays in the writing agent's memory; {obs}")
sys.exit(0 if good else 1)
