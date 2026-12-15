"""#413 memctl: `inspect` without --scope fails with an uncaught InvalidArgumentError.

Bug signal: memctl inspect --json (no --scope) on a seeded SQLite memory db exits non-zero / raises.
Fixed: exit 0, payload scope is None and stats count every scope (2 active records); an invalid scope
prints "Error: invalid scope" with exit 1.
Fix PR: #431 (merged to dev 2026-10-26).
Source: written from fix PR 431 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
from pathlib import Path

from typer.testing import CliRunner

from openminion.modules.memory import cli as memory_cli
from openminion.modules.memory.models import MemoryRecord
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

db, trace = Path("memory.db").resolve(), Path("memory_trace.jsonl").resolve()
trace.write_text("", encoding="utf-8")
store = SQLiteMemoryStore(db)
try:
    for rid, scope in (("tabs", "agent:a"), ("indent", "agent:history")):
        store.put(MemoryRecord(id=rid, scope=scope, type="fact", key=None, title="Prefer tabs", content="I prefer tabs.",
                               created_at="2026-10-01T00:00:00+00:00", updated_at="2026-10-01T00:00:00+00:00"))
finally:
    store.close()


def memctl(*args):
    return CliRunner().invoke(memory_cli._build_app(), ["inspect", *args, "--trace-file", str(trace), "--db", str(db)])


r = memctl("--json")
if r.exit_code != 0:
    exc = f"{type(r.exception).__name__}: {r.exception}" if r.exception else r.output[-200:]
    print(f"BUG: memctl inspect --json without --scope exit={r.exit_code} ({exc})")
    sys.exit(1)
payload = json.loads(r.stdout)
count = payload["stats"].get("active_record_count")
bad = memctl("--scope", "not-a-scope", "--json")
bad_out = (bad.output or "") + (getattr(bad, "stderr", "") or "")
if payload.get("scope") is not None or count != 2:
    print(f"BUG: inspect without --scope payload scope={payload.get('scope')!r} active_record_count={count}")
    sys.exit(1)
if bad.exit_code != 1 or "invalid scope" not in bad_out.lower():
    print(f"BUG: invalid scope not reported as CLI error: exit={bad.exit_code} exc={bad.exception!r}")
    sys.exit(1)
print(f"FIXED: inspect without --scope exit 0, scope=None, active_record_count={count}; invalid scope exit 1")
sys.exit(0)
