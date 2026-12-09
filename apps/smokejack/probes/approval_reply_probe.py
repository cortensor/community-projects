"""Answer the text confirmation prompt in the same session: does the pending tool then run?"""
from openminion import APIRuntime, Agent, tool
from smokejack.diagnose import ensure_tools_visible

calls = []

@tool(name="wipe_cache", description="Wipe the cache.", dangerous=True, min_scope="WRITE_SAFE")
def wipe_cache(name: str) -> dict:
    calls.append(name)
    return {"status": "wiped", "name": name}

seen = []
rt = APIRuntime.from_config_path(None, logging_mode="interactive")
ensure_tools_visible(rt, [wipe_cache])
a = Agent(runtime=rt, tools=[wipe_cache], forced_tools=["wipe_cache"], session_id="probe-reply",
          instructions="Call the tool, then say done.")
r1 = a.run("Call wipe_cache with name tmp.", timeout_seconds=240, approval_callback=lambda *x: seen.append(x) or True)
print("1:", r1.text[:80].replace("\n", " | "), "| run_state", r1.run_state, "| metadata keys", sorted(r1.metadata)[:12])
b = Agent(runtime=rt, tools=[wipe_cache], session_id="probe-reply", instructions="Call the tool, then say done.")
r2 = b.run("allow_once", timeout_seconds=240)
print("2:", r2.text[:200].replace("\n", " | "))
rt.close()
print("callback calls:", len(seen), "tool calls:", calls)
