"""#910 approvals: persist pending approval requests and add a restart-safe pending list.

Accepted fix: PR #911 "persist durable approval requests and add a pending list" (merged 2026-12-01).
What is tested, offline: the real producer path. The daemon's per-turn approval callback
(_approval_callback_for_turn) is driven with a real TurnHandle, which writes approval.requested /
approval.resolved session events via its on_event hook. While the request is pending, a SECOND
APIRuntime opened on the same config (no live handle, as after a restart) must list it via
list_pending_approvals; after a deny it must not.
Not proven: that a model-driven tool call reaches this callback (needs a real provider), and the
HTTP route wiring. Only the TurnHandle lookup on the runtime manager is redirected to the test handle.
Bug: no list_pending_approvals reader exists, or the pending list is wrong. Fixed: listed while
pending, gone after resolve.
Source: issue text + PR #911 (daemon.py, turn_handle.py, api/queries/sessions.py).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import asyncio
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

try:
    from openminion.api.queries.sessions import list_pending_approvals
except ImportError as exc:
    if "list_pending_approvals" not in str(exc):  # a broken import is not the missing reader
        raise
    print(f"BUG: no pending-approval reader ({exc})")
    sys.exit(1)

subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = Path(".openminion/agents.json")
if not cfg.exists():
    print("config init failed")
    sys.exit(3)

from openminion.api.runtime import APIRuntime
from openminion.services.runtime import daemon
from openminion.services.runtime.turn_handle import TurnHandle

TRACE = "trace-910"


def ids(payload):
    return [str(a.get("approval_id")) for a in payload.get("approvals", [])]


runtime = APIRuntime.from_config_path(str(cfg.resolve()))
reader = None
try:
    sid = runtime.sessions.resolve_session(agent_id="main", channel="console", target="cli-user").id
    handle = TurnHandle(trace_id=TRACE, on_cancel=lambda _t: True, agent_id="main", session_id=sid)
    manager = getattr(runtime, "runtime_manager", None)
    if manager is None:
        runtime.runtime_manager = SimpleNamespace(get_turn_handle=lambda t: handle if t == TRACE else None)
    else:
        manager.get_turn_handle = lambda t: handle if t == TRACE else None
    callback = daemon._approval_callback_for_turn(
        runtime=runtime, request=SimpleNamespace(trace_id=TRACE, session_id=sid), timeout_seconds=60)
    if callback is None:
        print("approval callback not built for the test handle")
        sys.exit(3)
    result = {}
    worker = threading.Thread(target=lambda: result.setdefault("approved", asyncio.run(
        callback("file.write", {"path": "notes.txt", "content": "x"}, "cb-910", {}))), daemon=True)
    worker.start()
    deadline = time.monotonic() + 15
    while handle._pending_approval is None and time.monotonic() < deadline:
        time.sleep(0.05)
    pending = handle._pending_approval
    if pending is None:
        print("TurnHandle never raised the approval request")
        sys.exit(3)
    reader = APIRuntime.from_config_path(str(cfg.resolve()))  # fresh runtime: no live handle
    before = list_pending_approvals(None, session_id=sid, runtime=reader)
    handle.resolve_approval(approval_id=pending.approval_id, decision="deny")
    worker.join(timeout=15)
    after = list_pending_approvals(None, session_id=sid, runtime=reader)
finally:
    if reader is not None:
        reader.close()
    runtime.close()

if ids(before) == [pending.approval_id] and ids(after) == []:
    print(f"FIXED: producer-written request listed by a fresh runtime while pending, gone after deny "
          f"(approved={result.get('approved')})")
    sys.exit(0)
print(f"BUG: pending list wrong: before={ids(before)} after={ids(after)} expected [{pending.approval_id}] then []")
sys.exit(1)
