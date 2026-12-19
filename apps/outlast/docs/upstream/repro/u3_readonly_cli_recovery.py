# `a2actl agents list` on a shared store marks another process's running job FAILED/STALE_JOB.
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

JOB = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.run")
release = threading.Event()  # the job handler below runs until this is set


def show(label, job):
    print(f"{label:<27} state={job.state:7} error={job.error} result={job.result_inline}")


with tempfile.TemporaryDirectory() as tmp:
    db, config = f"{tmp}/state.db", f"{tmp}/a2a.json"
    storage = {"state": {"path": db}, "audit": {"backend": "memory"}}
    cfg = {"storage": storage, "artifacts": {"root": tmp}, "recovery": {"stale_heartbeat_sec": 1}}
    Path(config).write_text(json.dumps(cfg))  # stale_heartbeat_sec defaults to 300
    stores = dict(state_store=SQLiteStateStore(db), audit_store=MemoryAuditStore())
    server = A2ARuntime(**stores, recovery_stale_heartbeat_sec=1)
    server.register_agent("worker", ["work."], lambda envelope: release.wait() and {"done": True})
    task = server.job_start(Envelope.new(**JOB, type="job.start", idempotency_key="key-1"))
    time.sleep(1.5)
    show("before the CLI command", server.job_status(task))
    cli = [sys.executable, "-m", "openminion.modules.a2a", "--config", config, "agents", "list"]
    print("a2actl agents list -> exit", subprocess.run(cli, capture_output=True).returncode)
    show("after the CLI command", server.job_status(task))
    release.set()
    time.sleep(0.5)
    show("after the handler returned", server.job_status(task))
