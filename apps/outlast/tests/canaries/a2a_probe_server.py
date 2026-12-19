"""A plain OpenMinion A2A server with one job handler. Used only to show upstream behaviour.

usage: a2a_probe_server.py <state.db> <stale_seconds> <effects.log> <ok|boom>
Prints "port <n>" once it is listening.
"""

import sys
import time

from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage.memory import MemoryAuditStore
from openminion.modules.a2a.storage.store import SQLiteStateStore
from openminion.modules.a2a.transport.http_server import A2AHTTPServer

TOKEN = "t" * 32
db, stale, effects, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]


def log(line: str) -> None:
    with open(effects, "a") as handle:
        handle.write(line + "\n")


def job(envelope, cancel_event=None):
    log(f"START {envelope.from_agent} {envelope.params}")
    if mode == "boom":
        raise RuntimeError("provider HTTP 502")
    time.sleep(envelope.params.get("sleep", 0))
    log(f"COMMIT {envelope.from_agent} {envelope.params}")
    return {"recorded": envelope.params, "for": envelope.from_agent}


runtime = A2ARuntime(
    state_store=SQLiteStateStore(db),
    audit_store=MemoryAuditStore(),
    recovery_stale_heartbeat_sec=stale,
)
runtime.register_agent("farm.office", ["ledger."], job, job_handler=job)
server = A2AHTTPServer(("127.0.0.1", 0), runtime=runtime, token=TOKEN)
print(f"port {server.server_address[1]}", flush=True)
server.serve_forever()
