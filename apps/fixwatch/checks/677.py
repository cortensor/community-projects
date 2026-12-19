"""#677 expired memory records stay retrievable: expires_at is only honoured by a manual `memory gc`.

Bug signal: SQLiteMemoryStore.retrieve_by_entities(["redis"]) returns a record whose expires_at is
three days in the past. Fixed: the expired record is not returned (a live control record still is).
Source: written from issue text.
"""
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

store = SQLiteMemoryStore(Path(os.getcwd()) / "memory.db")
now = datetime.now(timezone.utc)
scope = "agent:fixwatch"
store.upsert(scope, "fact", "expired-fact", {
    "content": {"text": "This fact expired three days ago."},
    "entities": ["redis"],
    "expires_at": (now - timedelta(days=3)).isoformat(),
})
store.upsert(scope, "fact", "live-fact", {
    "content": {"text": "This fact is still valid."},
    "entities": ["redis"],
    "expires_at": (now + timedelta(days=3)).isoformat(),
})
texts = sorted(str((r.content or {}).get("text", r.content)) if isinstance(r.content, dict) else str(r.content)
               for r in store.retrieve_by_entities(["redis"], [scope]))
store.close()

expired = any("expired" in t for t in texts)
live = any("still valid" in t for t in texts)
if expired:
    print(f"BUG: retrieve_by_entities returned expired record: {texts}")
    sys.exit(1)
if live:
    print(f"FIXED: only unexpired record returned: {texts}")
    sys.exit(0)
print(f"unexpected: {texts}")
sys.exit(2)
