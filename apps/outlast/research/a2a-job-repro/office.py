import sys, time
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage.store import SQLiteStateStore
from openminion.modules.a2a.storage.memory import MemoryAuditStore
from openminion.modules.a2a.transport.http_server import serve_a2a
db, port, stale, effects, boom = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]=="boom"
def log(s): open(effects,'a').write(s+"\n")
rt = A2ARuntime(state_store=SQLiteStateStore(db), audit_store=MemoryAuditStore(), recovery_stale_heartbeat_sec=stale)
def job(env, cancel=None):
    log(f"START {env.from_agent} {env.params}")
    if boom: raise RuntimeError("provider HTTP 502")
    time.sleep(env.params.get("sleep",0))
    log(f"COMMIT {env.from_agent} {env.params}")
    return {"recorded": env.params, "for": env.from_agent}
rt.register_agent("farm.office", ["ledger."], job, job_handler=job)
print("up", flush=True)
serve_a2a(rt, host="127.0.0.1", port=port, token="t"*32)
