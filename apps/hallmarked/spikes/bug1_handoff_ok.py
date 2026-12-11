"""Bug 1: the Handoff delegate tool reports ok=True even when the target did not do the work.

Calls the handler that `build_delegate_tool` compiles (the function the runtime invokes when a
model calls `transfer_to_<name>`), with real Agent targets on the `echo` provider.
"""
import inspect
import json
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("OPENMINION_HOME", tempfile.mkdtemp(prefix="om-bug1-"))
subprocess.run([os.path.join(os.path.dirname(sys.executable), "openminion"), "config", "init"],
               check=True, capture_output=True)

from pydantic import BaseModel  # noqa: E402

from openminion import Agent  # noqa: E402
from openminion.api.handoff import Handoff, build_delegate_tool  # noqa: E402


class Verdict(BaseModel):
    decision: str


def call(target: Agent, message: str) -> dict:
    tool = build_delegate_tool(Handoff(target=target, name="transfer_to_peer"))
    try:
        res = tool.handler({"message": message})
        return {"raised": None, "ok": res["ok"], "content_head": res["content"][:90],
                "run_state": res["data"].get("run_state")}
    except Exception as exc:  # noqa: BLE001
        return {"raised": type(exc).__name__, "detail": str(exc)[:120]}


cases = {}
with Agent(name="peer") as peer:
    cases["a control: target succeeds"] = call(peer, "summarise the diff")
with Agent(name="peer", output_type=Verdict) as typed_peer:
    cases["b target output fails validation"] = call(typed_peer, "not json at all")
with Agent(name="peer") as peer:
    cases["c target refuses an over-long task (13,000 chars)"] = call(peer, "x " * 6500)
cases["d handler signature (no approval/timeout/cancel passed)"] = {
    "handler_fn_params": list(inspect.signature(build_delegate_tool).parameters),
    "Agent.run_params": [p for p in inspect.signature(Agent.run).parameters if p != "self"],
}
for k, v in cases.items():
    print(json.dumps({"case": k, **v}))
