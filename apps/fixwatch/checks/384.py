"""#384 Agent.run returns run_state="completed" when the runtime hits an internal error.

Bug signal: an Agent turn whose @tool returns a non-JSON-serializable object yields
run_state="completed" with "State machine error: RUNTIME_ERROR ..." as the reply text.
Accepted fix: PR #405 (merged to dev 2026-10-25, f9c4f65; maintainer confirmed it ships in 0.1.12).
Fixed: run_state="failed" with metadata error_code="RUNTIME_ERROR". Any exception from Agent.run, or a
failure for another reason, exits 3 (no verdict).
Note: #384 stays open (awaiting-release) for the #527 approval-wait cancellation race, not for #405;
that race is not tested here.
Source: written from issue text. No provider/network: the built-in echo provider is patched
in-process to emit one tool call for bad_return (the reporter used a scripted local server).
"""
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash

import subprocess

init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
if init.returncode != 0:
    print(f"config init failed: {init.stderr[-300:]}")
    sys.exit(3)

from openminion import Agent
from openminion.modules.llm.providers.echo import adapter as echo
from openminion.modules.llm.schemas import ToolCall
from openminion.tools import tool

state = {"emitted": False}
_orig = echo.EchoProvider.complete


def scripted_complete(self, request, config):
    resp = _orig(self, request, config)
    names = [getattr(t, "name", None) for t in (getattr(request, "tools", None) or [])]
    if not state["emitted"] and "bad_return" in names:
        state["emitted"] = True
        resp = resp.model_copy(update={
            "tool_calls": [ToolCall(id="call_1", name="bad_return", arguments={})],
            "output_text": "", "finish_reason": "tool_calls"})
    return resp


echo.EchoProvider.complete = scripted_complete


class NotJSON:
    pass


@tool(idempotent=True, min_scope="READ_ONLY")
def bad_return() -> str:
    """Returns an object that cannot be JSON-serialized."""
    return NotJSON()


with Agent(tools=[bad_return], session_id="repro") as agent:
    res = agent.run("call the tool", timeout_seconds=60)

if not state["emitted"]:
    print("scripted tool call was never offered/emitted")
    sys.exit(3)
text = str(getattr(res, "text", "") or "")
if res.run_state == "completed" and ("RUNTIME_ERROR" in text or "serializ" in text.lower()):
    print(f"BUG: run_state={res.run_state!r} text={text[:120]!r}")
    sys.exit(1)
code = dict(res.metadata or {}).get("error_code")
if res.run_state == "failed" and code == "RUNTIME_ERROR":
    print(f"FIXED: run_state={res.run_state!r} error_code={code!r}")
    sys.exit(0)
print(f"unexpected: run_state={res.run_state!r} error_code={code!r} text={text[:120]!r}")
sys.exit(3)
