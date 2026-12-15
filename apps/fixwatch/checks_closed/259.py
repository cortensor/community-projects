"""#259 tool(fn, dangerous=True, ...) silently drops its options; tool(fn, name=...) returns the inner wrapper.

Bug signal: the call form tool(fn, dangerous=True, min_scope=..., idempotent=True, tags=...) yields a
tool_decl with default risk metadata, or tool(fn, name="lookup_order") returns a function with no tool_decl.
Fixed: the call form equals the decorator form (same metadata) and tool(fn, name=...) is a named tool.
Fix PR: #263 (merged 2026-10-14; decorator.py returns _wrap(func)).
Source: written from fix PR 263 diff (issue repro).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion import tool


def delete_tree(path: str) -> dict:
    """Delete a directory tree."""
    return {"deleted": path}


opts = dict(dangerous=True, min_scope="POWER_USER", idempotent=True, tags=("fs",))
deco = tool(**opts)(delete_tree).tool_decl
call = tool(delete_tree, **opts).tool_decl
meta = lambda d: (d.dangerous, d.idempotent, tuple(d.tags), d.min_scope)
if meta(deco) != (True, True, ("fs",), "POWER_USER"):
    print(f"control failed: decorator form metadata {meta(deco)}")
    sys.exit(3)


def lookup(order_id: str) -> dict:
    """Look up an order."""
    return {"order": order_id}


renamed = tool(lookup, name="lookup_order")
decl = getattr(renamed, "tool_decl", None)
problems = []
if meta(call) != meta(deco):
    problems.append(f"call-form metadata {meta(call)} != decorator {meta(deco)}")
if decl is None or decl.name != "lookup_order":
    problems.append(f"tool(fn, name=...) -> {renamed!r} tool_decl.name={getattr(decl, 'name', None)!r}")
if problems:
    print("BUG: " + "; ".join(problems))
    sys.exit(1)
print(f"FIXED: call form keeps {meta(call)}; renamed tool is {decl.name!r}")
sys.exit(0)
