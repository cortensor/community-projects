"""#950 memory: re-superseding an already-superseded record raises raw sqlite3.IntegrityError instead of InvalidArgumentError.

Bug signal: second supersede_by_contradiction("old", "newer") raises sqlite3.IntegrityError.
Fixed: it raises InvalidArgumentError.
Source: reporter's snippet adapted.
"""
import datetime
import sqlite3
import sys
import tempfile
from pathlib import Path

from openminion.modules.memory.errors import InvalidArgumentError
from openminion.modules.memory.models import MemoryRecord
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

d = Path(tempfile.mkdtemp(prefix="om-repro-"))
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
s = SQLiteMemoryStore(d / "m.db")
for rid in ("old", "new", "newer"):
    s.put(MemoryRecord(id=rid, scope="agent:x", type="fact", content=f"v {rid}",
                       key=f"k_{rid}", created_at=now, updated_at=now, source="user_said"))
s.supersede_by_contradiction("old", "new")
try:
    s.supersede_by_contradiction("old", "newer")
except InvalidArgumentError as e:
    print(f"FIXED: InvalidArgumentError - {str(e)[:90]}")
    sys.exit(0)
except sqlite3.IntegrityError as e:
    print(f"BUG: sqlite3.IntegrityError - {str(e)[:90]}")
    sys.exit(1)
print("second supersede succeeded silently (neither bug nor documented fix)")
sys.exit(2)
