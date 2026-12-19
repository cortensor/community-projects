"""#602 brain: truncated or safety-filtered provider responses are reported as a normal stop.

Bug signal: a provider answer with finish_reason "length" / "content_filter" comes back from
Agent.run with turn metadata finish_reason="stop" (indistinguishable from a finished answer).
Accepted fix: PR #694 (merged to dev 2026-11-16, 81567d8): the accepted answer's provider finish
reason reaches turn metadata (reporter re-verified on published 0.1.23).
Fixed: for both reasons run_state == "completed" and metadata finish_reason equals the provider reason,
and an unpatched control turn still reports "stop" (otherwise exit 3: no verdict). The patched
provider must be called in both turns, else exit 3.
Not checked: the replacement family (freshness rewrite, meta overrides keep "stop").
Source: written from issue text. No provider/network: the built-in echo provider is patched
in-process to report the truncated finish reason (the reporter used a local OpenAI-compatible stub).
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

_orig = echo.EchoProvider.complete
provider_reason = {"value": "length"}
hit = set()  # reasons the patched provider actually answered with


def scripted_complete(self, request, config):
    hit.add(provider_reason["value"])
    resp = _orig(self, request, config)
    return resp.model_copy(update={"finish_reason": provider_reason["value"],
                                   "output_text": "partial answer that got cut off"})


with Agent(session_id="s-control") as agent:
    ctrl = agent.run("hello", timeout_seconds=60)
ctrl_fr = dict(ctrl.metadata or {}).get("finish_reason")
if ctrl.run_state != "completed" or ctrl_fr != "stop":
    print(f"unexpected control turn: run_state={ctrl.run_state!r} finish_reason={ctrl_fr!r}")
    sys.exit(3)

echo.EchoProvider.complete = scripted_complete
seen = {}
for reason in ("length", "content_filter"):
    provider_reason["value"] = reason
    with Agent(session_id=f"s-{reason}") as agent:
        res = agent.run("hello", timeout_seconds=60)
    md = dict(res.metadata or {})
    seen[reason] = (res.run_state, md.get("finish_reason"), md.get("tool_loop_termination_reason"))

if hit != {"length", "content_filter"}:
    print(f"patched echo provider was not called for both turns; cannot decide {seen}")
    sys.exit(3)
if all(st == "completed" and fr == reason for reason, (st, fr, _) in seen.items()):
    print(f"FIXED: (run_state, finish_reason, termination) = {seen}; control stop")
    sys.exit(0)
if all(st == "completed" and fr == "stop" for st, fr, _ in seen.values()):
    print(f"BUG: (run_state, finish_reason, termination) = {seen}")
    sys.exit(1)
print(f"unexpected: (run_state, finish_reason, termination) = {seen}")
sys.exit(3)
