# U1: draft issue for openminion/openminion

Status: drafted, not filed. Type: bug.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2a: `job_start` returns the existing task when an idempotency key is reused with different params or a different `from_agent`

---

## Summary

`A2ARuntime.job_start` matches a reused idempotency key on `(type, resolved agent, method, session)` only. If the key exists, it returns the earlier `task_id` without comparing `params` or `from_agent`. `call` has rejected the same reuse with `IDEMPOTENCY_CONFLICT` since #670. `job_start` does not.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py` there is byte-identical to the 0.1.27 wheel.

## Reproduction

In-process, in-memory stores, no network. Save as `u1_job_key_reuse.py` and run `python u1_job_key_reuse.py`.

```python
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
```

## Output

```
job  agent.a sold=20  -> {'recorded': {'sold': 20}, 'for': 'agent.a'}
job  agent.a sold=999 -> same task: True {'recorded': {'sold': 20}, 'for': 'agent.a'}
job  agent.b sold=5   -> same task: True {'recorded': {'sold': 20}, 'for': 'agent.a'}
call agent.a sold=20  -> {'recorded': {'sold': 20}, 'for': 'agent.a'}
call agent.a sold=999 -> IDEMPOTENCY_CONFLICT
call agent.b sold=5   -> {'recorded': {'sold': 5}, 'for': 'agent.b'}
```

## Expected and actual

All six requests use the key `key-1` and the same agent and method.

| Request | `call` | `job_start` |
| --- | --- | --- |
| same sender, same params | cached result | same task |
| same sender, different params | `IDEMPOTENCY_CONFLICT` | same task, the first request's result |
| different sender | runs as its own call | same task, the first sender's result |

Expected: `job_start` treats a reused key as `call` does. It is a replay only when sender and params match; otherwise it raises `IDEMPOTENCY_CONFLICT`, or starts a separate job for a different sender.

Actual: rows two and three return the first job's `task_id`.

## Impact

The second caller gets a valid `task_id`, polls it to `SUCCESS`, and reads a result computed from another request's params. Its own request never runs and nothing reports that. In the repro, `agent.b` asked to record `sold=5`; nothing was recorded for it and it read back `agent.a`'s `sold=20`. Any key that is not derived from the full request (a date, a batch id) hits this when a payload is corrected and resubmitted.

This is a correctness report, not a security one: `docs/a2a-remote.md` already says token holders share a trust domain.

## Proposed fix

In `A2ARuntime._start_or_replay_job` (`modules/a2a/runtime.py`, line 188), bind the reservation to the request the way `_reserve_call` (line 680) does. `reserve_idempotency` is called at line 197 with no fingerprint, and line 202 returns `existing.task_id` unconditionally.

Two ways to do it:

1. Keep the job scope as it is and store `sha256` of `[from_agent, params]` in the existing `request_fingerprint` column; raise `IDEMPOTENCY_CONFLICT` on replay when the stored value differs. No schema change, and the `session_id` filter in `list_jobs` (`storage/store.py`, lines 372 to 377), which matches on the scope string, keeps working. A different sender with the same key gets a conflict, not its own job.
2. Move the sender into the scope as `call-v2` does, so a different sender gets its own job. This matches `call` exactly but changes `jobs.idempotency_scope`, which that `list_jobs` filter and the fallback in `_recover_stale_job` both depend on.

I ran option 1 as a subclass override of `_start_or_replay_job` on 0.1.27:

```
exact replay -> same task: True
agent.a sold=999 -> IDEMPOTENCY_CONFLICT
agent.b sold=20 -> IDEMPOTENCY_CONFLICT
first job: SUCCESS {'recorded': {'sold': 20}, 'for': 'agent.a'}
```

Two things to decide either way:

- Job rows written before the change have no fingerprint. #670 chose `IDEMPOTENCY_CONFLICT` for legacy call records; jobs need the same decision.
- The HTTP transport needs no change: `_handle_job_start` already sends `A2AError` through `_status_for_a2a_error`, which maps `IDEMPOTENCY_CONFLICT` to 409. `docs/a2a-remote.md` says "409 for a call idempotency conflict" and would need "call or job".

Is a fix along these lines in scope? If so, tell me which option and I will send a PR against `dev` with a regression test.

## Related

- #670 (merged 2026-11-06), "fix(a2a): bind call replays to sender and arguments": the same binding for `call`.
- #662 (merged 2026-11-06), "fix(a2a): prevent duplicate execution of unresolved calls": scoped to synchronous call recovery.
- I searched open and closed issues and PRs and found no report of this for jobs.

---

## Our notes (not part of the issue)

- Tracked by: `tests/canaries/test_a2a_jobs.py::test_b4_job_key_reuse_ignores_arguments_and_sender` (bug B4 in the design doc). When upstream fixes this, that canary fails and tells us to drop our workaround.
- Repro file: `docs/upstream/repro/u1_job_key_reuse.py`. Run from the project root with `uv run python docs/upstream/repro/u1_job_key_reuse.py`. The script above is that file, byte for byte.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "job_start idempotency" and "job.start idempotency key": no results. "IDEMPOTENCY_CONFLICT": #670 only. "a2a idempotency": #670, #446, #581, #62, #308, #467, none about job keys. "a2a job": 11 results, none about key reuse. No existing report.
- The option 1 check was a scratch subclass, not a patch to the package. It has not been run against the upstream test suite.
- The design doc lists U1 and U2 as the first two to file. `CONTRIBUTING.md` asks that a report be validated before a PR, which is why the issue ends with a question and not a patch.
