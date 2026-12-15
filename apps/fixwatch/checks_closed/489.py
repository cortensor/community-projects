"""#489 a2a: MemoryAuditStore.query_audit ignores since_ts/until_ts.

Bug signal: query_audit({"since_ts": newer}) on the in-memory audit store still returns the older record.
Fixed: since_ts / until_ts windows return only the records inside them (matching the SQLite store).
Fix PR: #509 (merged to dev 2026-11-01).
Source: written from fix PR 509 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from datetime import datetime, timedelta, timezone

from openminion.modules.a2a.models import AuditRecord
from openminion.modules.a2a.storage.memory import MemoryAuditStore

store = MemoryAuditStore()
start = datetime.now(timezone.utc) - timedelta(minutes=5)
for offset, name in enumerate(("old", "recent")):
    store.append_audit(AuditRecord(ts=(start + timedelta(minutes=offset)).isoformat(), msg_id=f"msg-{name}",
                                   trace_id=f"trace-{name}", from_agent="tester", to_agent="err", to_capability=None,
                                   type="call", method="job.status", status="FAILED", error_code="FAILED"))
older, newer = start.isoformat(), (start + timedelta(minutes=1)).isoformat()
since = [r.msg_id for r in store.query_audit({"since_ts": newer})]
until = [r.msg_id for r in store.query_audit({"until_ts": older})]
if since != ["msg-recent"] or until != ["msg-old"]:
    print(f"BUG: since_ts={newer} -> {since}, until_ts={older} -> {until}")
    sys.exit(1)
print(f"FIXED: since_ts -> {since}, until_ts -> {until}")
sys.exit(0)
