"""#606 file.search expects `query` while file.find expects `pattern`, and neither accepts the other.

Bug signal: file.search called with {"pattern": "beta"} fails validation (or finds nothing) while
{"query": "beta"} finds the line.
Fixed: `pattern` is accepted as an alias for file.search's `query` and returns the same matches;
unknown keys (`grep`) are still rejected (control).
Fix PR: #609 (merged to dev 2026-11-05).
Source: written from fix PR 609 tests.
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
(root / "notes.txt").write_text("alpha\nbeta\n", encoding="utf-8")
registry = ToolRegistry()
file_plugin.register(registry)
ctx = ToolExecutionContext(channel="console", target="cli-user",
                           metadata={"workspace_root": str(root), "tool_workspace_root": str(root)})


def search(args):
    return execute_tool_spec_call(tool=registry.get("file.search"), arguments=args, context=ctx)


by_query = search({"query": "beta"})
if not (by_query.ok and by_query.data.get("matches")):
    print(f"control failed: query search ok={by_query.ok} error={by_query.error!r}")
    sys.exit(3)
if search({"grep": "beta"}).ok:
    print("control failed: unknown key `grep` was accepted")
    sys.exit(3)
by_pattern = search({"pattern": "beta"})
if not by_pattern.ok or by_pattern.data.get("matches") != by_query.data["matches"]:
    print(f"BUG: file.search(pattern=...) ok={by_pattern.ok} error={(by_pattern.error or '')[:150]!r}")
    sys.exit(1)
print(f"FIXED: pattern alias finds {len(by_pattern.data['matches'])} match(es), same as query")
sys.exit(0)
