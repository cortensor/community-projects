"""#813 tool: add file.mkdir and file.copy to the file family.

Feature check. Bug (absent): the file plugin registers no file.mkdir or no file.copy.
Fixed: both are registered, file.mkdir creates an empty directory and file.copy copies a file's
bytes into it.
Source: written from issue text.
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
from openminion.tools.file.plugin import register

registry = ToolRegistry()
register(registry)
missing = []
for name in ("file.mkdir", "file.copy"):
    try:
        registry.get(name)
    except KeyError:
        missing.append(name)
if missing:
    print(f"BUG: not registered: {missing}")
    sys.exit(1)

ctx = ToolExecutionContext(channel="console", target="cli-user", metadata={})
Path("src.txt").write_bytes(b"hello fixwatch")
mk = execute_tool_spec_call(tool=registry.get("file.mkdir"), arguments={"path": "newdir"}, context=ctx)
cp = execute_tool_spec_call(tool=registry.get("file.copy"),
                            arguments={"source": "src.txt", "destination": "newdir/dst.txt"}, context=ctx)
made = Path("newdir").is_dir()
copied = Path("newdir/dst.txt").is_file() and Path("newdir/dst.txt").read_bytes() == b"hello fixwatch"
if made and copied:
    print(f"FIXED: mkdir ok={mk.ok}, copy ok={cp.ok}, dst bytes match")
    sys.exit(0)
print(f"unexpected: registered but mkdir ok={mk.ok} made={made} copy ok={cp.ok} copied={copied} "
      f"{str(mk.data)[:80]} {str(cp.data)[:80]}")
sys.exit(3)
