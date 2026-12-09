"""Does submit_turn emit an approval chunk for an action_policy 'ask' rule on a dangerous @tool?"""
import sys, time
from openminion import APIRuntime, tool
from smokejack.diagnose import ensure_tools_visible

calls = []

@tool(name="wipe_cache", description="Wipe the cache.", dangerous=True, min_scope="WRITE_SAFE")
def wipe_cache(name: str) -> dict:
    calls.append(name)
    return {"status": "wiped", "name": name}

rt = APIRuntime.from_config_path(None, logging_mode="interactive")
print(ensure_tools_visible(rt, [wipe_cache]))
# register the tool for the run the way Agent does
from openminion.modules.tool.framework import derive_tool_specs
specs = []
with rt.tools.temporary_registration_lock:
    for spec in derive_tool_specs(wipe_cache.tool_family_spec()):
        spec.prompt_visible_runtime_name = True
        rt.tools.add(spec); specs.append(spec.name)
    try:
        h = rt.submit_turn(payload={"message": "Call wipe_cache with name tmp, then say done.", "session_id": "probe-stream",
                                    "timeout_seconds": 240, "deliver": False,
                                    "allowed_tools": ["wipe_cache"], "forced_tools": ["wipe_cache"]})
        t0 = time.time()
        for chunk in h.stream(timeout_s=240):
            print(f"{time.time()-t0:5.1f}s", chunk.kind, {k: v for k, v in chunk.data.items() if k in ("phase", "tool_name", "approval_id")} if chunk.kind == "approval" else "")
            if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
                print("resolve ->", h.resolve_approval(approval_id=chunk.data["approval_id"], decision="allow_once"))
        r = h.result(timeout_s=60)
        print("final:", r.final_text[:200])
    finally:
        for n in reversed(specs):
            rt.tools.unregister(n)
rt.close()
print("tool calls:", calls)
