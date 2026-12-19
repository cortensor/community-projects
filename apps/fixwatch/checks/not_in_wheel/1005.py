"""#1005 `mcp_publish` with an empty `include_tools` publishes every runtime tool.

Bug signal: build_runtime_published_tools with {"enabled": true} and no include_tools publishes the
whole runtime registry (control: include_tools ["time.*"] publishes only time.* tools).
Fixed: an empty include list publishes nothing, or enabling without an include list is rejected.
Source: written from issue text. Checked in-process on an echo config (no stdio server).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess
from pathlib import Path

subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
               capture_output=True, text=True, timeout=120)
cfg = Path(".openminion/agents.json")
if not cfg.exists():
    print("config init failed")
    sys.exit(3)

from openminion.api.runtime import APIRuntime
from openminion.tools.mcp.server.published import build_runtime_published_tools

runtime = APIRuntime.from_config_path(str(cfg.resolve()))
try:
    control = build_runtime_published_tools(runtime, publish_config={"enabled": True, "include_tools": ["time.*"]})
    try:
        published = build_runtime_published_tools(runtime, publish_config={"enabled": True})
    except (ValueError, TypeError) as exc:
        print(f"FIXED: enabling without include_tools rejected: {exc}")
        sys.exit(0)
finally:
    runtime.close()

if not control:
    print("control failed: include_tools ['time.*'] published nothing")
    sys.exit(3)
if len(published) > len(control):
    print(f"BUG: empty include_tools published {len(published)} tools (control time.* = {len(control)})")
    sys.exit(1)
print(f"FIXED: empty include_tools published {len(published)} tools (control time.* = {len(control)})")
sys.exit(0)
