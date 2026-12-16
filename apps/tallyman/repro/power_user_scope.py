"""An approved call to a POWER_USER @tool: does approval_callback=True let it run?"""
import json, os, sys, tempfile

_home = tempfile.mkdtemp(prefix="om-scope-")  # keep the runtime state out of the caller's home
os.environ.update(OPENMINION_HOME=_home, OPENMINION_DATA_ROOT=os.path.join(_home, ".openminion"))
from tallyman.fixtures.scripted_provider import ScriptedProvider, configure_openminion
import openminion
from openminion import Agent, tool

ran = []
@tool(name="run_power", min_scope="POWER_USER", idempotent=False)
def run_power(x: str) -> str:
    """Execute something on the host."""
    ran.append(("power", x)); return "ran"

@tool(name="run_write", min_scope="WRITE_SAFE", idempotent=False)
def run_write(x: str) -> str:
    """Change something locally."""
    ran.append(("write", x)); return "ran"

def tool_call(name):
    state = {"n": 0}
    def reply(body):
        state["n"] += 1
        has_tool_result = any(m.get("role") == "tool" for m in body.get("messages", []))
        if body.get("tools") and not has_tool_result:
            return {"content": None, "tool_calls": [{"id": f"call_{state['n']}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps({"x": "1"})}}]}
        return "done"
    return reply

print("openminion", openminion.__version__)
for name, fn in (("run_power", run_power), ("run_write", run_write)):
    asked = []
    def approve(tool_name, args, approval_id):
        asked.append(tool_name); return True
    with ScriptedProvider(reply=tool_call(name)) as sp:
        cfg = configure_openminion(sp.base_url)
        with Agent(config_path=cfg, tools=[fn], forced_tools=[name], session_id=f"s-{name}") as a:
            r = a.run("go", approval_callback=approve, timeout_seconds=120)
    print(f"{name}: approval asked={asked} executed={[k for k,_ in ran if 'run_'+k==name]} "
          f"run_state={r.run_state} tool_errors={r.stats.get('tool_errors') if r.stats else None} text={r.text[:110]!r}")
