"""#474 @tool handler crashes with TypeError for functions with positional-only parameters.

Accepted fix: PR #500 (bind named JSON arguments to positional-only parameters, 0.1.18) for sync
handlers. The issue stays OPEN (status:awaiting-release): the maintainer requires sync AND async
positional-only tools to work through ordinary SDK tool execution, and the async case depends on
the #612 fix, PR #833 (merged 2026-11-23). So this check covers the full state the label claims,
not only the sync part; expect first FIXED at the first release with both #500 and #833.
Tested: two echo-provider Agent.run turns whose scripted first reply calls, with {"a": 2, "b": 3},
(1) a sync `def add(a, b, /)` @tool and (2) an async `async def add(a, b, /)` @tool. FIXED only if
both runs complete and each handler body ran exactly once. Rejecting positional-only parameters
at decoration is not the accepted fix and reports BUG.
Source: reporter's snippet adapted; harness shared with checks/612.py.
"""
import os
import subprocess
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode != 0:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)

from openminion import Agent, tool
from openminion.modules.llm.providers.echo import adapter as echo
from openminion.modules.llm.schemas import ToolCall

state = {"target": None, "emitted": False, "calls": {"sync_add": 0, "async_add": 0}}
_orig = echo.EchoProvider.complete


def scripted(self, request, config):
    resp = _orig(self, request, config)
    names = [getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])]
    if not state["emitted"] and state["target"] in names:
        state["emitted"] = True
        call = ToolCall(id="c1", name=state["target"], arguments={"a": 2, "b": 3})
        return resp.model_copy(update={"tool_calls": [call], "output_text": "", "finish_reason": "tool_calls"})
    return resp


echo.EchoProvider.complete = scripted


def sync_add(a: int, b: int, /) -> int:
    """Adds two ints."""
    state["calls"]["sync_add"] += 1
    return a + b


async def async_add(a: int, b: int, /) -> int:
    """Adds two ints asynchronously."""
    state["calls"]["async_add"] += 1
    return a + b


def run_case(fn):
    try:
        decorated = tool(idempotent=True, min_scope="READ_ONLY")(fn)
    except (TypeError, ValueError) as exc:
        if "positional" in str(exc).lower():
            return False, f"{fn.__name__}: rejected at decoration ({exc})"
        raise
    state.update(target=fn.__name__, emitted=False)
    with Agent(tools=[decorated], session_id=f"fw474-{fn.__name__}") as agent:
        res = agent.run("call the tool", timeout_seconds=60)
    if not state["emitted"]:
        print(f"{fn.__name__} was never offered to the provider; cannot decide")
        sys.exit(3)
    text = str(getattr(res, "text", "") or "")
    md = str(dict(res.metadata or {}))
    n = state["calls"][fn.__name__]
    desc = f"{fn.__name__}: run_state={res.run_state} handler_calls={n} text={text[:80]!r}"
    if "coroutine" in (text + md).lower() or "positional-only" in (text + md) or n == 0:
        return False, desc
    if res.run_state == "completed" and n == 1:
        return True, desc
    print(f"unexpected: {desc} md={md[:200]}")
    sys.exit(3)


results = [run_case(sync_add), run_case(async_add)]
summary = " | ".join(d for _, d in results)
if all(ok for ok, _ in results):
    print(f"FIXED: sync and async positional-only tools run through Agent.run; {summary}")
    sys.exit(0)
part = "sync ok, async fails" if results[0][0] else ("async ok, sync fails" if results[1][0] else "both fail")
print(f"BUG: {part}; {summary}")
sys.exit(1)
