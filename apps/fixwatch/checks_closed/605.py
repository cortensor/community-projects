"""#605 file.read: offset/max_chars are undocumented and a truncated read gives no way to continue.

Bug signal: a truncated file.read (max_chars=100) returns no `next_offset`, or the next_offset does
not equal offset + returned_length, or reading at next_offset does not resume the text.
Fixed: truncated reads report next_offset = offset + returned_length and a continuation read resumes
exactly there; a complete read carries no next_offset (control).
Fix PR: #608 (merged to dev 2026-11-05).
Source: written from fix PR 608 tests (behavioural asserts only; schema wording not checked).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from pathlib import Path

from openminion.modules.tool.base import ToolExecutionContext
from openminion.modules.tool.registry import ToolRegistry
from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call
from openminion.tools.file import plugin as file_plugin

root = Path.cwd()
full = "".join(f"line {i:04d}\n" for i in range(1, 1201))
(root / "big.txt").write_text(full, encoding="utf-8")
(root / "small.txt").write_text("short\n", encoding="utf-8")
registry = ToolRegistry()
file_plugin.register(registry)
ctx = ToolExecutionContext(channel="console", target="cli-user",
                           metadata={"workspace_root": str(root), "tool_workspace_root": str(root)})


def read(**args):
    r = execute_tool_spec_call(tool=registry.get("file.read"), arguments=args, context=ctx)
    if not r.ok:
        print(f"file.read {args} failed: {r}")
        sys.exit(3)
    return r


small = read(path="small.txt")
if "short" not in (small.content or ""):
    print(f"control failed: small read content={small.content!r}")
    sys.exit(3)

first = read(path="big.txt", max_chars=100, offset=20)
d = dict(first.data or {})
problems = []
if not d.get("truncated"):
    problems.append(f"truncated={d.get('truncated')!r}")
nxt = d.get("next_offset")
if nxt is None:
    problems.append("no next_offset on truncated read")
elif nxt != 20 + d.get("returned_length", -1):
    problems.append(f"next_offset={nxt} != 20+returned_length={d.get('returned_length')}")
else:
    second = read(path="big.txt", offset=nxt)
    if not (second.content or "").startswith(full[nxt:nxt + 10]):
        problems.append(f"continuation at {nxt} starts {second.content[:20]!r}, want {full[nxt:nxt + 10]!r}")
if "next_offset" in (small.data or {}):
    problems.append("complete read carries next_offset")
if problems:
    print(f"BUG: {problems}")
    sys.exit(1)
print(f"FIXED: truncated read next_offset={nxt}, continuation resumes")
sys.exit(0)
