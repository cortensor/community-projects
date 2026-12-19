"""#824 memory: purge_soft_deleted compares expires_at as text.

Bug signal: purge_soft_deleted hard-deletes a live record with a future negative-offset expiry or a
non-expiry string ("!", "2020-02-30..."), and/or leaves an expired positive-offset record.
Fixed: only past_pos_offset is purged.
Source: reporter's snippet adapted.
"""
import datetime
import pathlib
import sys
import tempfile

from openminion.modules.memory.models import MemoryRecord
from openminion.modules.memory.runtime.purge import purge_soft_deleted
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

d = tempfile.mkdtemp()
store = SQLiteMemoryStore(pathlib.Path(d) / "mem.db")
now = datetime.datetime.now(datetime.timezone.utc)
future_neg = (now + datetime.timedelta(hours=4)).astimezone(datetime.timezone(datetime.timedelta(hours=-12))).isoformat()
past_pos = (now - datetime.timedelta(hours=4)).astimezone(datetime.timezone(datetime.timedelta(hours=14))).isoformat()
ids = {"future_neg_offset": future_neg, "past_pos_offset": past_pos,
       "non_expiry_bang": "!", "invalid_date": "2020-02-30T00:00:00+00:00"}
for rid, exp in ids.items():
    store.put(MemoryRecord(id=rid, scope="agent:test", type="fact", content=rid,
                           created_at=now.isoformat(), updated_at=now.isoformat(), expires_at=exp))
purge_soft_deleted(store)
alive = {rid: store.get(rid) is not None for rid in ids}
bad = [rid for rid in ("future_neg_offset", "non_expiry_bang", "invalid_date") if not alive[rid]]
if alive["past_pos_offset"]:
    bad.append("past_pos_offset left unpurged")
if bad:
    print(f"BUG: wrong purge result {alive}")
    sys.exit(1)
print(f"FIXED: purge kept live/non-expiry rows and removed expired one {alive}")
sys.exit(0)
