"""#269 Agent(tools=[]) exposes every default tool; no way to run a tool-free SDK turn.

Bug signal: Agent(tools=[])._build_payload(...) has no "allowed_tools" key, so the runtime falls back
to the default tool set (same payload as tools=None).
Fixed: tools=[] sends allowed_tools=[] while tools=None still omits it (control: tools=["file.read"]).
Fix PR: #272 (merged 2026-10-15; agent.py _tools_supplied).
Source: written from fix PR 272 diff + tests/api/test_tool_controls.py::test_empty_tools_differs_from_defaults
(payload half only; the provider-request half needs the local HTTP fixture).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion import Agent

empty = Agent(tools=[])._build_payload("x")
default = Agent()._build_payload("x")
named = Agent(tools=["file.read"])._build_payload("x")
if named.get("allowed_tools") != ["file.read"]:
    print(f"control failed: tools=['file.read'] payload allowed_tools={named.get('allowed_tools')!r}")
    sys.exit(3)
if "allowed_tools" in default:
    print(f"control failed: tools=None now sends allowed_tools={default['allowed_tools']!r}")
    sys.exit(3)
if empty.get("allowed_tools") != []:
    print(f"BUG: Agent(tools=[]) payload allowed_tools={empty.get('allowed_tools', '<absent>')!r} (same as default tools)")
    sys.exit(1)
print("FIXED: Agent(tools=[]) sends allowed_tools=[]; tools=None omits it")
sys.exit(0)
