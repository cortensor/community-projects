"""#365 export: transcript export sorts tied event ids as strings (event 10 before event 2).

Bug signal: with 12 runtime session events sharing one created_at, `export transcript --include-events`
(run_export, jsonl) emits them in an order different from SessionStore.list_events (e.g. 1,10,11,12,2,...).
Fixed: exported event order equals the store's insertion order.
Fix PR: #370 (merged to dev 2026-10-23).
Source: written from fix PR 370 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import contextlib
import io
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = Path(".openminion/agents.json").resolve()
if not cfg.exists():
    print(f"config init failed rc={p.returncode} {p.stderr[-200:]}")
    sys.exit(3)

from openminion.base.config import load_config
from openminion.cli.commands.export import run_export
from openminion.modules.storage import build_runtime_storage

db = Path(load_config(str(cfg)).storage.path)
if not db.is_absolute():
    db = (cfg.parent / db) if not (Path.cwd() / db).parent.exists() else (Path.cwd() / db)
TIED = "2026-10-22T01:00:00+00:00"
storage = build_runtime_storage(db)
try:
    session = storage.sessions.resolve_session(agent_id="openminion", channel="console", target="focus",
                                               session_id="tied-session")
    with patch("openminion.modules.storage.runtime.session_store.lifecycle.utc_now_iso", return_value=TIED):
        for i in range(12):
            storage.sessions.append_event(session_id=session.id, event_type="probe.tick", payload={"i": i})
    store_ids = [str(e.id if hasattr(e, "id") else e["id"]) for e in storage.sessions.list_events(session_id=session.id, newest_first=False)]
finally:
    storage.close()

out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = run_export(SimpleNamespace(config=str(cfg), session_id="tied-session", format="jsonl", output="",
                                    include_events=True))
if rc != 0:
    print(f"export failed rc={rc} {out.getvalue()[-200:]}")
    sys.exit(3)
exported = [str(r["id"]) for r in map(json.loads, out.getvalue().splitlines()) if r.get("type") != "message"]
if len(store_ids) != 12 or sorted(exported) != sorted(store_ids):
    print(f"setup: store={store_ids} exported={exported}")
    sys.exit(3)
if exported != store_ids:
    print(f"BUG: tied events exported as {exported}, store order {store_ids}")
    sys.exit(1)
print(f"FIXED: tied events exported in insertion order {exported}")
sys.exit(0)
