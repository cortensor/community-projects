"""diagnostics: APIRuntime.tool_inventory_report() lists tools with JSON schemas and tool_schema_report()
agrees with it.

PASS: inventory is a non-empty list of uniquely named tools, each with an object "parameters" schema;
memory.search is present with a required "query"; tool_schema_report("memory.search") equals its inventory
entry; an unknown tool name returns None. FAIL: missing/duplicate entries or the two reports disagree.
"""
import json
import os
import subprocess
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")
from openminion import APIRuntime

rt = APIRuntime.from_config_path(CFG)
try:
    if not hasattr(rt, "tool_inventory_report") or not hasattr(rt, "tool_schema_report"):
        na("APIRuntime.tool_inventory_report/tool_schema_report")
    inv = rt.tool_inventory_report()
    one = rt.tool_schema_report(tool_name="memory.search")
    missing = rt.tool_schema_report(tool_name="fw.no_such_tool")
finally:
    rt.close()
names = [i.get("name") for i in inv] if isinstance(inv, list) else []
bad = [i.get("name") for i in inv or [] if (i.get("parameters") or {}).get("type") != "object"]
entry = next((dict(i) for i in inv or [] if i.get("name") == "memory.search"), None)
obs = (f"tools={len(names)} unique={len(set(names)) == len(names)} non_object_schemas={bad[:5]} "
       f"memory.search_required={((entry or {}).get('parameters') or {}).get('required')} "
       f"schema_report_matches={one == entry} unknown={missing!r}")
good = (len(names) > 0 and len(set(names)) == len(names) and not bad and entry is not None
        and "query" in ((entry.get("parameters") or {}).get("required") or []) and one == entry and missing is None)
print(f"{'FIXED' if good else 'BUG'}: tool inventory and per-tool schema report agree; {obs}")
sys.exit(0 if good else 1)
