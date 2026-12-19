# A running job gets no heartbeat: a second runtime on the store fails it and its result is lost.
import tempfile
import time

from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

JOB = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.run")


def slow_handler(envelope):
    time.sleep(5)
    print("handler: work done, returning its result")
    return {"done": True}


def open_runtime(tmp):  # recovery_stale_heartbeat_sec defaults to 300; 1 keeps the repro short
    stores = dict(state_store=SQLiteStateStore(f"{tmp}/state.db"), audit_store=MemoryAuditStore())
    return A2ARuntime(**stores, recovery_stale_heartbeat_sec=1)


def show(who, job):
    beat, error = job.heartbeat_at[14:23], (job.error or {}).get("code")
    print(f"{who} state={job.state:7} heartbeat_at={beat} error={error} result={job.result_inline}")


with tempfile.TemporaryDirectory() as tmp:
    owner = open_runtime(tmp)
    owner.register_agent("worker", ["work."], slow_handler)
    task = owner.job_start(Envelope.new(**JOB, type="job.start", idempotency_key="key-1"))
    time.sleep(0.5)
    show("owner  t=0.5s", owner.job_status(task))
    time.sleep(1.5)
    show("owner  t=2.0s", owner.job_status(task))
    second = open_runtime(tmp)  # another server or CLI on the same store
    show("second t=2.0s", second.job_status(task))
    time.sleep(3.5)
    show("owner  t=5.5s", owner.job_status(task))
