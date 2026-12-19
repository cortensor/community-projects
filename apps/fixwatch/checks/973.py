"""#973 Agent shared-runtime Handoff/subagent fails with ToolRuntimeError when sharing a @tool function.

Bug signal: parent and child Agents share one APIRuntime and the same @tool `lookup_price`; while
the parent's run-scoped registration is active, child._register_tools_for_run (the frame a handoff
enters) raises ToolRuntimeError "Tool already registered: lookup_price".
Fixed: the child reuses the existing spec (does not report it as newly added), the tool stays
registered after the child's cleanup, and a *distinct* tool with the same name is still refused with
"Tool already registered" (any other ToolRuntimeError exits 3).
Source: written from issue text (drives the named private frame directly; no model call).
"""
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from openminion import Agent, tool
from openminion.api import APIRuntime
from openminion.modules.tool.errors import ToolRuntimeError


@tool
def lookup_price(symbol: str) -> str:
    "Look up token price."
    return f"{symbol}:100"


def _other(symbol: str) -> str:
    "A different tool with the same runtime name."
    return "other"


_other.__name__ = "lookup_price"
other_lookup = tool(_other)

p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = (Path(".openminion") / "agents.json").resolve()
if not cfg.exists():
    print(f"config init failed rc={p.returncode}: {(p.stdout + p.stderr)[-200:]}")
    sys.exit(3)

rt = APIRuntime.from_config_path(str(cfg))
try:
    parent = Agent(runtime=rt, tools=[lookup_price])
    child = Agent(runtime=rt, tools=[lookup_price])
    stranger = Agent(runtime=rt, tools=[other_lookup])
    registry = rt.tools
    with registry.temporary_registration_scope(), ExitStack() as parent_scope:
        p_names, p_profiles = parent._register_tools_for_run(registry, parent_scope)
        try:
            with ExitStack() as child_scope:
                c_names, c_profiles = child._register_tools_for_run(registry, child_scope)
                Agent._unregister_tools(registry, c_names, c_profiles)
        except ToolRuntimeError as exc:
            if "already registered" not in str(exc).lower():
                print(f"unexpected ToolRuntimeError: {exc}")
                sys.exit(3)
            print(f"BUG: child registration raised ToolRuntimeError: {exc}")
            sys.exit(1)
        still = registry.get("lookup_price") is not None
        try:
            with ExitStack() as s_scope:
                s_names, s_profiles = stranger._register_tools_for_run(registry, s_scope)
                Agent._unregister_tools(registry, s_names, s_profiles)
            distinct_raises = False
        except ToolRuntimeError as exc:
            if "already registered" not in str(exc).lower():  # #973 acceptance: the distinct-name collision refusal
                print(f"unexpected ToolRuntimeError for the distinct same-name tool: {exc}")
                sys.exit(3)
            distinct_raises = True
        Agent._unregister_tools(registry, p_names, p_profiles)
finally:
    close = getattr(rt, "close", None)
    if close:
        close()

desc = f"child newly_added={c_names} tool_kept_after_child_cleanup={still} distinct_collision_raises={distinct_raises}"
if "lookup_price" not in c_names and still and distinct_raises:
    print(f"FIXED: {desc}")
    sys.exit(0)
print(f"unexpected: {desc}")
sys.exit(3)
