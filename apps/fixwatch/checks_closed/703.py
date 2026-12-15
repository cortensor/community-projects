"""#703 subagent(parent, tools=[...]) crashes with TypeError when passed @tool-decorated functions.

Bug signal: child.subagent_context.tool_allowlist keeps the raw function, so as_inbound_metadata()
(called on every child.run) raises "TypeError: sequence item 0: expected str instance, function found".
Fixed: the allowlist holds resolved names and the metadata joins to "check_syntax,safe.read,custom.verify".
Fix PR: #704 (merged 2026-11-08).
Source: written from fix PR 704 tests/api/test_handoff.py::test_subagent_accepts_decorated_tools_in_allowlist
(allowlist + metadata asserts; no runtime turn).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
from pathlib import Path

from openminion import Agent, subagent, tool


@tool
def check_syntax(message: str) -> str:
    return f"checked:{message}"


@tool(name="custom.verify")
def verify(message: str) -> str:
    return f"verified:{message}"


cfg = Path("agents.json")
cfg.write_text(json.dumps({"providers": {"echo": {"enabled": True}},
                           "agents": {"default": {"provider": "echo", "model": "echo"}}}), encoding="utf-8")
parent = Agent(name="parent", config_path=str(cfg.resolve()))
child = subagent(parent, name="child", tools=[check_syntax, "safe.read", verify])
want = ("check_syntax", "safe.read", "custom.verify")
allow = tuple(child.subagent_context.tool_allowlist)
try:
    meta = child.subagent_context.as_inbound_metadata().get("subagent_tool_allowlist")
except TypeError as exc:
    meta = f"TypeError: {exc}"
if allow != want or meta != ",".join(want):
    print(f"BUG: tool_allowlist={allow!r} metadata={meta!r}")
    sys.exit(1)
print(f"FIXED: tool_allowlist={allow!r} metadata={meta!r}")
sys.exit(0)
