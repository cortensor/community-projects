"""#612 tools: async @tool handlers are never awaited; the tool result is a coroutine object.

Accepted fix: PR #833 (await a returned coroutine in run_tool_spec, the ordinary brain caller),
merged 2026-11-23. The earlier #614 (registry dispatcher execute_tool_spec_call) was called
incomplete: 0.1.23 still fails through Agent.run with "Object of type coroutine is not JSON
serializable", so this check does not call the dispatcher directly.
Tested: an echo-provider Agent.run whose scripted first reply calls an async @tool with
{"a": 2, "b": 3}. BUG if "coroutine" shows up in the answer/metadata, or the run fails without the
handler running. FIXED if the run completes and the handler ran exactly once.
Source: written from the issue thread (faust-dark's 0.1.23 Agent.run report) and #833.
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

state = {"emitted": False, "calls": 0}
_orig = echo.EchoProvider.complete


def scripted(self, request, config):
    resp = _orig(self, request, config)
    names = [getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])]
    if not state["emitted"] and "async_add" in names:
        state["emitted"] = True
        return resp.model_copy(update={"tool_calls": [ToolCall(id="c1", name="async_add", arguments={"a": 2, "b": 3})],
                                       "output_text": "", "finish_reason": "tool_calls"})
    return resp


echo.EchoProvider.complete = scripted


@tool(idempotent=True, min_scope="READ_ONLY")
async def async_add(a: int, b: int) -> int:
    """Adds two ints asynchronously."""
    state["calls"] += 1
    return a + b


with Agent(tools=[async_add], session_id="fw612") as agent:
    res = agent.run("call the tool", timeout_seconds=60)
if not state["emitted"]:
    print("tool was never offered to the provider; cannot decide")
    sys.exit(3)
text = str(getattr(res, "text", "") or "")
md = str(dict(res.metadata or {}))
obs = f"run_state={res.run_state} handler_calls={state['calls']} text={text[:100]!r}"
if "coroutine" in text.lower() or "coroutine" in md.lower() or (res.run_state == "failed" and state["calls"] == 0):
    print(f"BUG: {obs}")
    sys.exit(1)
if res.run_state == "completed" and state["calls"] == 1:
    print(f"FIXED: async handler awaited once through Agent.run; {obs}")
    sys.exit(0)
print(f"unexpected: {obs} md={md[:200]}")
sys.exit(3)
