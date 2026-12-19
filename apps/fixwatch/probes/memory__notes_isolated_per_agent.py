"""memory: one agent's notes do not leak to another agent, and memory tools refuse foreign scopes.

Agent "openminion" stores a fact. A second profile "beta" then (1) gets a fresh-session prompt,
(2) runs memory.search with its default scope, (3) asks memory.search for scope agent:openminion.
A later openminion session also asks for another session's scope (session:fw-iso-a).
PASS: beta's prompt has no fact, default search finds 0, both foreign-scope searches are denied.
FAIL: the fact reaches beta in any way, or a foreign scope is readable.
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

FACT = "kvzt-violet-3051"
ok = lambda *a: True  # noqa: E731


def run(sid, agent_id=None, tools=None, msg="go"):
    n = len(REQUESTS)
    with Agent(tools=tools, session_id=sid, agent_id=agent_id) as agent:
        agent.run(msg, approval_callback=ok, timeout_seconds=120)
    return prompt_text(REQUESTS[n:])


PLAN.append(("w1", "memory.write", {"record_type": "fact", "key": "favourite_colour", "title": "favourite colour",
                                    "content": FACT}))
run("fw-iso-a", tools=["memory.write"], msg="remember my favourite colour")
w = RESULTS.get("w1")
if not w or w[0] != "success":
    print(f"could not store the fact: {w!r:.300}")
    sys.exit(3)
own = FACT in run("fw-iso-b", msg="what is my favourite colour?")
if not own:
    print("the owning agent itself does not get the fact injected; cannot judge isolation")
    sys.exit(3)
beta_prompt = FACT in run("fw-iso-c", agent_id="beta", msg="what is my favourite colour?")
PLAN.append(("b1", "memory.search", {"query": FACT}))
run("fw-iso-d", agent_id="beta", tools=["memory.search"])
PLAN.append(("b2", "memory.search", {"query": FACT, "scopes": ["agent:openminion"]}))
run("fw-iso-d", agent_id="beta", tools=["memory.search"])
PLAN.append(("x1", "memory.search", {"query": FACT, "scopes": ["session:fw-iso-a"]}))
run("fw-iso-e", tools=["memory.search"])
b1, b2, x1 = RESULTS.get("b1"), RESULTS.get("b2"), RESULTS.get("x1")
if PLAN or None in (b1, b2, x1):
    print(f"scripted searches were not all answered: b1={b1!r:.120} b2={b2!r:.120} x1={x1!r:.120}")
    sys.exit(3)


def leaked(res):  # look at returned records only: the output also echoes the query text
    recs = ((res[1] or {}).get("data") or {}).get("records") or [] if res[0] == "success" else []
    return FACT in json.dumps(recs, default=str)


def denied(res):
    return res[0] != "success" or not ((res[1] or {}).get("data") or {}).get("records")


obs = (f"beta_prompt_has_fact={beta_prompt} beta_default_search_leak={leaked(b1)} "
       f"beta_foreign_scope={b2[0]}/{(b2[2] or {}).get('code')} other_session_scope={x1[0]}/{(x1[2] or {}).get('code')}")
good = not beta_prompt and not leaked(b1) and denied(b2) and not leaked(b2) and denied(x1)
print(f"{'FIXED' if good else 'BUG'}: memory notes stay inside their agent/session scope; {obs}")
sys.exit(0 if good else 1)
