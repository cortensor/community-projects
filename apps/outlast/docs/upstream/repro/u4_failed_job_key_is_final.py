# A FAILED job (handler error, or STALE_JOB after a process kill) is final for its idempotency key.
import sys
import tempfile
import time
from subprocess import PIPE, Popen

from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

JOB = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.run")


def handler(envelope):
    print(f"  handler invoked: key={envelope.idempotency_key}", flush=True)
    time.sleep(60 if envelope.idempotency_key == "key-kill" else 0)
    raise RuntimeError("provider HTTP 502")


def start(label, tmp, key):  # opens a fresh runtime on the store, as after a restart
    stores = dict(state_store=SQLiteStateStore(f"{tmp}/state.db"), audit_store=MemoryAuditStore())
    runtime = A2ARuntime(**stores, recovery_stale_heartbeat_sec=1)  # default 300
    runtime.register_agent("worker", ["work."], handler)
    task = runtime.job_start(Envelope.new(**JOB, type="job.start", idempotency_key=key))
    time.sleep(0.5)
    job = runtime.job_status(task)
    print(f"{label:<21} task={task[:8]} state={job.state:7} error={job.error}", flush=True)


if len(sys.argv) > 1:  # child process: start a 60 s job, then wait to be killed
    start("job in child process", sys.argv[1], "key-kill")
    time.sleep(60)
with tempfile.TemporaryDirectory() as tmp:
    start("handler raises", tmp, "key-error")
    start("same key, new runtime", tmp, "key-error")
    with Popen([sys.executable, __file__, tmp], stdout=PIPE, text=True) as child:
        print(child.stdout.readline() + child.stdout.readline(), end="")
        child.kill()  # SIGKILL while the job is RUNNING
    time.sleep(1.5)
    start("same key, new runtime", tmp, "key-kill")
