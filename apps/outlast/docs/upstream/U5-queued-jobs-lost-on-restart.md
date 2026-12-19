# U5: draft issue for openminion/openminion

Status: drafted, not filed. Type: enhancement.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2a: jobs accepted by `job_start` but still queued when the process dies are never run after a restart (the envelope is not persisted)

---

## Summary

`job_start` returns a `task_id` once the job row is written and the work is submitted to a `ThreadPoolExecutor` with `max_workers=8` (`modules/a2a/runtime.py`, lines 92 and 104). The envelope, with its params, sender and meta, exists only in that executor's queue. If the process dies, the next runtime has nothing to run a queued job with: the `jobs` table has no params column. Recovery can only mark it `FAILED/STALE_JOB`.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py` and `modules/a2a/storage/store.py` there are byte-identical to the 0.1.27 wheel.

## Reproduction

No network. SQLite state store in a temp directory. The script re-invokes itself as a child process that accepts 12 jobs, of which 8 start and 4 queue, then the parent sends `SIGKILL` and opens a new runtime on the store. The threshold is 1 second here; the default is 300. Save as `u5_queued_jobs_lost.py` and run `python u5_queued_jobs_lost.py`.

```python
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
```

## Output

```
12 jobs accepted; before the kill: {('RUNNING', None): 8, ('PENDING', None): 4}
after the kill and a restart:      {('FAILED', 'STALE_JOB'): 12}
```

## Expected and actual

Expected: a job the runtime accepted and never started is run after a restart.

Actual: all 12 jobs are `FAILED/STALE_JOB`. The 4 that never started get the same state, error and `current_step` (`recovery_failed`) as the 8 that were interrupted mid-handler. The only trace left of the difference is `progress`, measured as 0.0 for the 4 and 0.1 for the 8.

## Impact

Every caller that got a `task_id` was told the work was accepted. After a restart, a third of them in this repro have a failed job whose handler never saw the request, and since a failed job is final for its key, none of them can resubmit under the same key. With the default 300 second threshold the same run leaves the jobs reporting `RUNNING` (8) and `PENDING` (4) after the restart, with no handler alive, until they pass the threshold. A burst larger than `max_workers` followed by a deploy or a crash is enough to hit this.

## Proposed change

Persist what is needed to start the job, and re-queue jobs that never started.

1. Store the envelope with the job. `_start_or_replay_job` (line 188) builds the `JobRecord` at line 217 and has the envelope in hand. This needs a nullable column on `jobs` (`modules/a2a/storage/store.py`, table definition at line 74; `_ensure_store_column` is already used there to add `request_fingerprint`) and the same field in the memory store.
2. In `recover_stale_jobs` (line 326), treat `PENDING` and `RUNNING` differently. A `PENDING` job with a stored envelope and a registered handler can be submitted again, because its handler never ran. A `RUNNING` job stays as it is today: the outcome is unknown, so `STALE_JOB`.
3. Handlers are registered after the constructor returns, so re-queueing cannot happen inside `__init__`. It needs an explicit step after registration, such as the `serve` startup path.

Two smaller steps, if the above is too much for now:

- Give never-started jobs a distinct error code or `current_step`, so callers can tell "safe to resubmit" from "outcome unknown".
- State in the docs that `job_start` acceptance is not durable across a restart.

A note on existing data: the `JOB_QUEUED` audit record is built with the full envelope (`payload=envelope.to_dict()`), but `audit_record_for_storage` drops it unless `storage.audit.capture_payloads` is true (default false), audit writes are best-effort (`_append_audit` logs and swallows failures), and the runtime never reads the record back. So the audit trail is not a substitute.

## Related

- #662 (merged 2026-11-06), "fix(a2a): prevent duplicate execution of unresolved calls": recovery rules for synchronous calls only.
- #446 (open), PostgreSQL `storage migrate` and shared `alembic_version`: relevant to any A2A schema change, not to this behavior.
- I searched open and closed issues and PRs and found no report of this.

---

## Our notes (not part of the issue)

- Tracked by: `tests/canaries/test_a2a_jobs.py::test_b3_queued_jobs_lost_on_kill` (bug B3 in the design doc).
- Repro file: `docs/upstream/repro/u5_queued_jobs_lost.py`. Run from the project root with `uv run python docs/upstream/repro/u5_queued_jobs_lost.py`. The script above is that file, byte for byte.
- The `progress` and `current_step` values come from a scratch variant of the repro, which printed:

  ```
  before the kill: {('RUNNING', 'executing', 0.1, None): 8, ('PENDING', 'queued', 0.0, None): 4}
  after restart:   {('FAILED', 'recovery_failed', 0.1, 'STALE_JOB'): 8, ('FAILED', 'recovery_failed', 0.0, 'STALE_JOB'): 4}
  ```

- The default-threshold sentence in Impact comes from the same scratch variant run without `recovery_stale_heartbeat_sec=1`:

  ```
  before the kill: {('RUNNING', 'executing', 0.1, None): 8, ('PENDING', 'queued', 0.0, None): 4}
  after restart:   {('RUNNING', 'executing', 0.1, None): 8, ('PENDING', 'queued', 0.0, None): 4}
  threshold: 300 | handlers alive in this process: 0
  ```

  Not measured: waiting out the full 300 seconds. That those jobs then fail is shown by the 1 second run only.
- Not measured: the Postgres state store. Everything here ran on SQLite and the memory store.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "a2a requeue", "a2a pending jobs", "a2a queued", "a2a max_workers", "a2a job restart", "a2a crash": no results. No existing report.
- This is a design change with a schema change. Per `CONTRIBUTING.md` it needs a reviewed proposal before any PR. File it after U1, U2 and U4, since the answer to U4 shapes it.
