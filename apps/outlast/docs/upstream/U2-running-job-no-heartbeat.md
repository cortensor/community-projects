# U2: draft issue for openminion/openminion

Status: drafted, not filed. Type: bug.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2a: a running job gets no heartbeat, so a second runtime on the same store fails it as `STALE_JOB` and its result is discarded

---

## Summary

`heartbeat_at` is written only when a job changes state (`_job_patch`, `modules/a2a/runtime.py` line 897). Nothing refreshes it while the handler runs. Any other `A2ARuntime` opened on the same state store therefore sees a job as stale once it has run longer than `recovery_stale_heartbeat_sec` (default 300), and marks it `FAILED/STALE_JOB`. When the handler then returns, `_mark_job_success` finds a terminal job and drops the result.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py` there is byte-identical to the 0.1.27 wheel.

## Reproduction

In-process, SQLite state store in a temp directory, no network. The threshold is set to 1 second so the script takes about 6 seconds; with the default, the same happens to any job that runs longer than 300 seconds. Save as `u2_no_heartbeat.py` and run `python u2_no_heartbeat.py`.

```python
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
```

## Output

```
owner  t=0.5s state=RUNNING heartbeat_at=07:03.927 error=None result=None
owner  t=2.0s state=RUNNING heartbeat_at=07:03.927 error=None result=None
second t=2.0s state=FAILED  heartbeat_at=07:05.944 error=STALE_JOB result=None
handler: work done, returning its result
owner  t=5.5s state=FAILED  heartbeat_at=07:05.944 error=STALE_JOB result=None
```

`heartbeat_at` (shown as `MM:SS.mmm`) does not move between 0.5 s and 2.0 s while the handler runs. The second runtime's `job_status` call rewrites the job to `FAILED`. The handler finishes normally; the job stays `FAILED` and has no result.

## Expected and actual

Expected: a job whose handler is alive in its own runtime is not reported stale by another runtime, and its result is stored when the handler returns.

Actual: the job is failed by whichever runtime looks at it next, and the finished work is thrown away.

A second runtime fails the job in two places: `A2ARuntime.__init__` calls `recover_stale_jobs()` (line 109), and `job_status` recovers any task that is not in that runtime's own `_futures` (line 272). Runtimes are built by every `a2actl` command except `storage` and remote `call --url` (`_build_runtime`, `modules/a2a/cli.py` line 238), by `build_external_a2a_runtime` (`modules/a2a/endpoint.py`, lines 46 and 51) and by the brain adapter (`modules/brain/adapters/a2a/runtime.py`, line 475). `docs/a2a-remote.md` describes runtimes sharing one persistent store.

## Impact

With defaults, a job that runs longer than five minutes is lost as soon as anything else opens the store. The work is done and its side effects have happened, but the record says `FAILED/STALE_JOB` with no result. `job_start` with the same key then returns that failed task, so the caller cannot retry under the same key, and a retry under a new key repeats the side effects.

## Proposed fix

Refresh `heartbeat_at` for as long as a live runtime owns the job.

- Smallest change: in `_run_job` (line 394), run a timer that calls `state_store.update_job(task_id, {"heartbeat_at": iso_now()})` every `recovery_stale_heartbeat_sec / 3` under `self._lock`, skips a job that is already terminal, and stops in a `finally`. `update_job` already accepts `heartbeat_at` (`storage/store.py`, line 294).
- Queued jobs age the same way: a `PENDING` job waiting behind `max_workers` running handlers also passes the threshold. One keeper thread per runtime that refreshes every task in `self._futures` covers both states and costs one thread, not one per job.
- Optional hardening: `_mark_job_success` (line 545) returns `False` when the job is already terminal. Letting the owning runtime overwrite a `STALE_JOB` failure (not a `CANCELED` job) would keep the result when a heartbeat is missed, for example after the host was suspended.

I ran the first option as a subclass override of `_run_job` on 0.1.27, with a 3 second handler, the same 1 second threshold, and an unpatched second runtime:

```
owner  t=0.5s state=RUNNING heartbeat_at=51:05.383 error=None result=None
owner  t=2.0s state=RUNNING heartbeat_at=51:06.739 error=None result=None
second t=2.0s state=RUNNING heartbeat_at=51:06.739 error=None result=None
handler: work done, returning its result
owner  t=3.5s state=SUCCESS heartbeat_at=51:08.053 error=None result={'done': True}
```

Is a fix along these lines in scope? If so I will send a PR against `dev` with a regression test.

## Related

- #662 (merged 2026-11-06), "fix(a2a): prevent duplicate execution of unresolved calls": handles unresolved synchronous calls; jobs are not covered.
- #1046 and #1049 (open): HTTP handler errors in `job_status` and `job_cancel`. Different defect, same endpoints.
- I searched open and closed issues and PRs and found no report of this.

---

## Our notes (not part of the issue)

- Tracked by: `tests/canaries/test_a2a_jobs.py::test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` (bug B5 in the design doc; that canary covers U2 and U3 together).
- Repro file: `docs/upstream/repro/u2_no_heartbeat.py`. Run from the project root with `uv run python docs/upstream/repro/u2_no_heartbeat.py`. The script above is that file, byte for byte. Timestamps in the output change per run.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "STALE_JOB", "heartbeat a2a", "recover_stale_jobs": no results. "a2a stale": #509, #69, #662, #70, #581, none about job heartbeats. "a2a recovery": #673, #662, #69, #70, #670, same. No existing report.
- Not measured: the 300 second default itself. The repro and the fix check both use a 1 second threshold; the code path is the same.
- The fix check was a scratch subclass, not a patch to the package. It has not been run against the upstream test suite.
- File this before U3. U3's worst effect depends on it.
