# U4: draft issue for openminion/openminion

Status: drafted, not filed. Type: question, with a docs fix either way.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2a: a failed job is final for its idempotency key (handler error, or `STALE_JOB` after a crash); is that intended, and can the docs say so?

---

## Summary

Once a job ends `FAILED`, `job_start` with the same idempotency key returns the same failed `task_id` and never runs the handler again. That holds when the handler raised (`JOB_FAILED`) and when the process died and recovery marked the job `STALE_JOB`. It may be the intended contract, but it is not written down: `docs/a2a-remote.md` has a "Retrying a synchronous call" section and nothing equivalent for jobs.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py` there is byte-identical to the 0.1.27 wheel.

## Reproduction

No network. SQLite state store in a temp directory. Each `start(...)` opens a new runtime on the store, as after a restart. The second half re-invokes the script as a child process, waits until its job is `RUNNING`, and sends `SIGKILL`. The threshold is 1 second here; the default is 300. Save as `u4_failed_job_key_is_final.py` and run `python u4_failed_job_key_is_final.py`.

```python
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
```

## Output

```
  handler invoked: key=key-error
handler raises        task=7907d6c6 state=FAILED  error={'code': 'JOB_FAILED', 'message': 'provider HTTP 502'}
same key, new runtime task=7907d6c6 state=FAILED  error={'code': 'JOB_FAILED', 'message': 'provider HTTP 502'}
  handler invoked: key=key-kill
job in child process  task=8cfe4ba5 state=RUNNING error=None
same key, new runtime task=8cfe4ba5 state=FAILED  error={'code': 'STALE_JOB', 'message': 'Job marked failed during recovery due to stale heartbeat'}
```

`handler invoked` appears once per key. The second `job_start` with each key returns the first task id, still `FAILED`.

Two more measurements on the same build:

- With the default 300 second threshold, after the kill and a restart the job reports `RUNNING` although no process is running it:

  ```
  job in child process         task=26d4c56c state=RUNNING error=None threshold=300s
  same key, new runtime        task=26d4c56c state=RUNNING error=None threshold=300s
  3 s later: RUNNING | jobs with a live handler in this process: 0
  ```

- A canceled job behaves the same way as a failed one:

  ```
  cancel -> CANCELED
  same key again -> same task: True state: CANCELED error: {'code': 'CANCELED', 'message': 'Job canceled'} handler runs: 1
  ```

## Expected and actual

I do not know which behavior is intended, so this is a question.

Actual: one key gets one attempt. `_start_or_replay_job` (`modules/a2a/runtime.py`, line 188) returns `existing.task_id` at line 202 whenever the key has a task, whatever state that task is in.

Expected, one of:

1. This is the contract, and the docs say so, including what a caller should do after `JOB_FAILED` and after `STALE_JOB`.
2. Some failed outcomes can be retried under the same key.

## Questions

1. Is "one key, one attempt" intended for jobs, including transient handler failures and `STALE_JOB`?
2. If yes, is a new key the supported way to retry? The call section's caveat would then apply to jobs too: check the downstream system first, because a `STALE_JOB` handler may have had effects.
3. If no, which outcomes should allow a re-run? A job that went stale while still `PENDING` is the clearest case, because its handler never started.

## Impact

A caller that follows the usual idempotency pattern, retrying with the same key until it succeeds, polls a failed task forever after one transient provider error or one restart. The way forward is a new key, so each caller has to invent an attempt-numbering scheme, and that gives up the deduplication the key was for. After a crash with defaults, the caller also sees `RUNNING` for up to five minutes for a job nothing is running.

## Proposed fix

Docs, whichever answer applies. Add a "Retrying a job" section to `docs/a2a-remote.md` next to "Retrying a synchronous call" that states:

- `job_start` with a key that already has a task returns that `task_id` in every state (`PENDING`, `RUNNING`, `SUCCESS`, `FAILED`, `CANCELED`) and does not run the handler again.
- `STALE_JOB` means the outcome is unknown: the handler may have run partly or fully.
- After a crash, a job can report `RUNNING` until `recovery.stale_heartbeat_sec` has passed.
- To run the work again, use a new key after checking the downstream system.

If same-key retry is wanted, lines 197 to 203 of `_start_or_replay_job` are where the existing job's state would be consulted. An explicit opt-in on the request would keep today's behavior as the default.

## Related

- #662 (merged 2026-11-06), "fix(a2a): prevent duplicate execution of unresolved calls": defined `IN_PROGRESS` and `OUTCOME_UNKNOWN` for calls and documented their retry rules. The PR was scoped to synchronous call recovery.
- #670 (merged 2026-11-06), "fix(a2a): bind call replays to sender and arguments".
- I searched open and closed issues and PRs and found no report or question about retrying jobs.

---

## Our notes (not part of the issue)

- Tracked by: `tests/canaries/test_a2a_jobs.py::test_b1_failed_job_is_permanent_for_its_key` and `tests/canaries/test_a2a_jobs.py::test_b2_killed_job_is_never_resumed` (bugs B1 and B2 in the design doc).
- Repro file: `docs/upstream/repro/u4_failed_job_key_is_final.py`. Run from the project root with `uv run python docs/upstream/repro/u4_failed_job_key_is_final.py`. The script above is that file, byte for byte. Task ids change per run.
- The 300 second and cancel measurements come from scratch scripts, not from the repro file. In the first block one `handler invoked` line is omitted here.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "a2a job retry", "a2a job restart", "a2a failed job", "a2a crash", "STALE_JOB": no results. "a2a recovery": #673, #662, #69, #70, #670, none about jobs. No existing report.
- This is a design question. Do not send a PR for same-key retry unless a maintainer asks for one. A docs PR is the likely outcome.
