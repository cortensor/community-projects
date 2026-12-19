# job_start replays ignore changed params and sender; call() rejects the same reuse.
import time

from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, MemoryStateStore

TO = dict(to_agent="worker", to_capability=None, method="ledger.ingest", idempotency_key="key-1")


def handler(envelope, cancel_event=None):
    return {"recorded": envelope.params, "for": envelope.from_agent}


def env(kind, sender, **params):
    return Envelope.new(**TO, type=kind, from_agent=sender, params=params)


def result(task_id):
    while not (job := runtime.job_status(task_id)).is_terminal():
        time.sleep(0.01)
    return job.result_inline


runtime = A2ARuntime(state_store=MemoryStateStore(), audit_store=MemoryAuditStore())
runtime.register_agent("worker", ["ledger."], handler, job_handler=handler)
first = runtime.job_start(env("job.start", "agent.a", sold=20))
changed = runtime.job_start(env("job.start", "agent.a", sold=999))
other = runtime.job_start(env("job.start", "agent.b", sold=5))
print("job  agent.a sold=20  ->", result(first))
print("job  agent.a sold=999 -> same task:", changed == first, result(changed))
print("job  agent.b sold=5   -> same task:", other == first, result(other))
print("call agent.a sold=20  ->", runtime.call(env("call", "agent.a", sold=20)).params["data"])
try:
    runtime.call(env("call", "agent.a", sold=999))
except A2AError as exc:
    print("call agent.a sold=999 ->", exc.code)
print("call agent.b sold=5   ->", runtime.call(env("call", "agent.b", sold=5)).params["data"])
