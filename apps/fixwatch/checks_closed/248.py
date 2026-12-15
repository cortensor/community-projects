"""#248 @tool-decorated functions passed via Agent(tools=...) are never exposed to the model.

Bug signal: the decorated tool's family spec carries no default-active exposure profile for it, so the
exposure service keeps it hidden and the entry call has tool_schema_count=0.
Fixed: tool_family_spec().exposure_profiles has one profile with tool_names {"ping"}, default_active=True,
and hyphen/underscore names get distinct profile ids.
Fix PR: #250 (merged 2026-10-13).
Source: written from fix PR 250 tests/tools/test_decorator.py (unit half; the Agent run half needs a fake runtime).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion import tool


@tool
def ping() -> str:
    return "pong"


@tool(name="lookup-order")
def lookup_hyphen() -> str:
    return "a"


@tool(name="lookup_order")
def lookup_underscore() -> str:
    return "b"


profiles = tuple(getattr(ping.tool_family_spec(), "exposure_profiles", None) or ())
visible = [p for p in profiles if p.tool_names == frozenset({"ping"}) and p.default_active]
if not visible:
    print(f"BUG: no default-active exposure profile for 'ping': {profiles!r}")
    sys.exit(1)
(h,) = lookup_hyphen.tool_family_spec().exposure_profiles
(u,) = lookup_underscore.tool_family_spec().exposure_profiles
if h.profile_id == u.profile_id:
    print(f"BUG: lookup-order and lookup_order share profile id {h.profile_id!r}")
    sys.exit(1)
print(f"FIXED: ping profile {visible[0].profile_id!r} default_active; distinct ids {h.profile_id!r} {u.profile_id!r}")
sys.exit(0)
