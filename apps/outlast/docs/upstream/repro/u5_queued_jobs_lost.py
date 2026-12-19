# Jobs accepted by job_start but still queued when the process dies are never run after a restart.
import sys
import tempfile
import time
from collections import Counter
from subprocess import PIPE, Popen

from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

JOB = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.run")


def open_runtime(tmp):  # defaults: max_workers=8, recovery_stale_heartbeat_sec=300
    stores = dict(state_store=SQLiteStateStore(f"{tmp}/state.db"), audit_store=MemoryAuditStore())
    runtime = A2ARuntime(**stores, recovery_stale_heartbeat_sec=1)
    runtime.register_agent("worker", ["work."], lambda envelope: time.sleep(60))
    return runtime


def summary(runtime):
    jobs = runtime.list_jobs()
    return dict(Counter((job.state, (job.error or {}).get("code")) for job in jobs))


if len(sys.argv) > 1:  # child process: accept 12 jobs, report their states, wait to be killed
    runtime = open_runtime(sys.argv[1])
    for n in range(12):
        runtime.job_start(Envelope.new(**JOB, type="job.start", idempotency_key=f"key-{n}"))
    time.sleep(1)
    print("12 jobs accepted; before the kill:", summary(runtime), flush=True)
    time.sleep(60)
with tempfile.TemporaryDirectory() as tmp:
    with Popen([sys.executable, __file__, tmp], stdout=PIPE, text=True) as child:
        print(child.stdout.readline(), end="")
        child.kill()  # SIGKILL: 8 handlers are running, 4 jobs are still queued
    time.sleep(1.5)
    runtime = open_runtime(tmp)  # restart; A2ARuntime.__init__ runs recover_stale_jobs()
    print("after the kill and a restart:     ", summary(runtime))
