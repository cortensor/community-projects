"""#751 cli: `openminion time <subcommand>` fails with tool_not_found on the default daemon route.

Bug signal: the HTTP tool route's schema lookup (APIRuntime.tool_schema_report, what
v1_tool_schema calls) returns None for "time.now", so POST /v1/tools/time.now/run is a 404.
Fixed: the lookup resolves "time.now". Checked in-process (no daemon, no port).
Source: written from issue text.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess
from pathlib import Path

p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = Path(".openminion/agents.json")
if not cfg.exists():
    print(f"config init failed rc={p.returncode} {p.stderr[-200:]}")
    sys.exit(3)

from openminion.api.runtime import APIRuntime

runtime = APIRuntime.from_config_path(str(cfg.resolve()))
try:
    report = runtime.tool_schema_report(tool_name="time.now")
    names = {item["name"] for item in runtime.tool_inventory_report()}
finally:
    close = getattr(runtime, "close", None)
    if close:
        close()
if report is None:
    print(f"BUG: tool_schema_report('time.now') is None; inventory has time={'time' in names} time.now={'time.now' in names}")
    sys.exit(1)
print(f"FIXED: tool_schema_report('time.now') -> name={report.get('name')}")
sys.exit(0)
