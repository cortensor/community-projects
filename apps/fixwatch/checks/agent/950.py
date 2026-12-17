import sys
import datetime, tempfile
from pathlib import Path
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
from openminion.modules.memory.models import MemoryRecord
from openminion.modules.memory.errors import InvalidArgumentError

d = Path(tempfile.mkdtemp(prefix="om-repro-"))
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
s = SQLiteMemoryStore(d / "m.db")
for rid in ("old", "new", "newer"):
    s.put(MemoryRecord(id=rid, scope="agent:x", type="fact", content=f"v {rid}",
                       key=f"k_{rid}", created_at=now, updated_at=now, source="user_said"))
s.supersede_by_contradiction("old", "new")
try:
    s.supersede_by_contradiction("old", "newer")  # 'old' is already superseded
    print("BUG: second supersede succeeded (should have failed)")
    sys.exit(1)
except InvalidArgumentError as e:
    print("FIXED: InvalidArgumentError -", str(e)[:90])
    sys.exit(0)
except Exception as e:
    print(f"BUG: {type(e).__module__}.{type(e).__name__} -", str(e)[:90])
    sys.exit(1)
