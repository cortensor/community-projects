"""Does approval_callback fire for a dangerous @tool? Does register_tool_risks stop READ_ONLY prompts?"""
import os, sys
from openminion import APIRuntime, Agent, tool
from smokejack.diagnose import register_tool_risks, ensure_tools_visible

calls = []

@tool(name="peek", description="Return a fixed word.", min_scope="READ_ONLY", idempotent=True)
def peek() -> dict:
    return {"word": "kumquat"}

@tool(name="wipe_cache", description="Wipe the cache.", dangerous=True, min_scope="WRITE_SAFE")
def wipe_cache(name: str) -> dict:
    calls.append(name)
    return {"status": "wiped", "name": name}

approvals = []
def approve(tool_name, args, approval_id):
    approvals.append((tool_name, args)); return True

rt = APIRuntime.from_config_path(None, logging_mode="interactive")
fns = [peek, wipe_cache]
print(ensure_tools_visible(rt, fns))
which = sys.argv[1]
agent = Agent(runtime=rt, tools=fns, forced_tools=[which], session_id=f"probe-{which}",
              instructions="Call the tool, then say done.")
try:
    r = agent.run("Use the tool now. For wipe_cache use name 'tmp'.", timeout_seconds=240, approval_callback=approve)
    print("TEXT:", r.text[:300])
finally:
    rt.close()
print("approvals:", approvals, "tool calls:", calls)
