# Reading state over A2A needs a `call`: every read needs a fresh idempotency key and leaves a row.
import sqlite3
import tempfile

from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

READ = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.status")
state = {"progress": 10}


def read(runtime, key):
    return runtime.call(Envelope.new(**READ, type="call", idempotency_key=key)).params


def rows(db):
    sql = "SELECT COUNT(*), SUM(LENGTH(result_inline_json)) FROM idempotency_keys"
    count, stored = sqlite3.connect(db).execute(sql).fetchone()
    return f"rows={count} stored_result_bytes={stored}"


with tempfile.TemporaryDirectory() as tmp:
    db = f"{tmp}/state.db"
    runtime = A2ARuntime(state_store=SQLiteStateStore(db), audit_store=MemoryAuditStore())
    runtime.register_agent("worker", ["work."], lambda envelope: dict(state))
    try:
        read(runtime, "")
    except A2AError as exc:
        print("read without a key ->", exc)
    print("read, key r1       ->", read(runtime, "r1"))
    state["progress"] = 90
    print("read, key r1 again ->", read(runtime, "r1"))
    print("read, key r2       ->", read(runtime, "r2"))
    print("idempotency_keys after 2 fresh-key reads:", rows(db))
    for n in range(1000):
        read(runtime, f"poll-{n}")
    print("idempotency_keys after 1000 more reads:  ", rows(db))
