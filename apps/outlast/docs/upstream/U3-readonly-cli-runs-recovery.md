# U3: draft issue for openminion/openminion

Status: drafted, not filed. Type: bug.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2actl: read-only commands (`agents list`, `errors`, `trace`, `job status`) run stale-job recovery and fail another process's running job

---

## Summary

`A2ARuntime.__init__` calls `self.recover_stale_jobs()` (`modules/a2a/runtime.py`, line 109), and `a2actl` builds a runtime for every command except `storage` and remote `call --url` (`modules/a2a/cli.py`, `main`, line 65). So a command that only lists agents writes to the `jobs` table: every `PENDING` or `RUNNING` job whose `heartbeat_at` is older than the threshold is marked `FAILED/STALE_JOB`, including jobs whose handlers are alive in another process.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py` and `modules/a2a/cli.py` there are byte-identical to the 0.1.27 wheel.

## Reproduction

No network. The script starts a job in its own process, which stands in for `a2actl serve`, then runs `python -m openminion.modules.a2a --config <tmp>/a2a.json agents list` as a subprocess on the same SQLite file. The handler blocks until the script releases it, so the result does not depend on timing. The threshold is 1 second here; the default is 300. Save as `u3_readonly_cli_recovery.py` and run `python u3_readonly_cli_recovery.py`.

```python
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
```

## Output

```
before the CLI command      state=RUNNING error=None result=None
a2actl agents list -> exit 0
after the CLI command       state=FAILED  error={'code': 'STALE_JOB', 'message': 'Job marked failed during recovery due to stale heartbeat'} result=None
after the handler returned  state=FAILED  error={'code': 'STALE_JOB', 'message': 'Job marked failed during recovery due to stale heartbeat'} result=None
```

The same measurement with other commands, each against a fresh running job:

| Command | Exit | Job before | Job after |
| --- | --- | --- | --- |
| `a2actl agents list` | 0 | `RUNNING` | `FAILED/STALE_JOB` |
| `a2actl errors` | 0 | `RUNNING` | `FAILED/STALE_JOB` |
| `a2actl trace no-such-trace` | 0 | `RUNNING` | `FAILED/STALE_JOB` |
| `a2actl job status <id of a different, finished job>` | 0 | `RUNNING` | `FAILED/STALE_JOB` |
| `a2actl storage --help` (builds no runtime) | 0 | `RUNNING` | `RUNNING` |

## Expected and actual

Expected: commands that only read do not change job state.

Actual: each of them fails every job in the store that looks stale, and exits 0 without saying so.

## Impact

An operator who checks on a long job with `a2actl agents list` or `a2actl job status` ends it. With defaults that is any job older than 300 seconds, because running jobs get no heartbeat (reported separately). The handler keeps running to completion, its result is discarded, and the idempotency key now points at a failed task.

## Proposed fix

- Do not run recovery in `A2ARuntime.__init__`. Either call `recover_stale_jobs()` explicitly from the code that owns job execution (`_run_serve`, `cli.py` line 76, and the long-lived runtimes), or add a constructor flag such as `recover_on_start` that `_build_runtime` (`cli.py` line 238) sets to `False` for one-shot commands.
- `job_status` (`runtime.py` lines 265 to 278) also recovers on read for any task that is not in the local `_futures`. In a CLI process that is every task, so the same flag should gate it and `a2actl job status` should report what is stored.
- If operators need to trigger recovery by hand, an explicit command for it would make the write visible.

This is related to the missing heartbeat but separate from it. Once running jobs heartbeat, a live job no longer looks stale and this stops destroying live work. What remains: read-only commands still write to the store; the CLI takes its threshold from its own `--config`, so, reading `_build_runtime`, a CLI started with a different config applies a different staleness rule to the server's jobs (I did not measure that case); and `build_external_a2a_runtime` (`modules/a2a/endpoint.py`, lines 46 and 51) and the brain adapter (`modules/brain/adapters/a2a/runtime.py`, line 475) run the same recovery on construction.

## Related

- #552 (merged 2026-11-02), "feat(a2a): add HTTP transport with token auth for cross-machine calls": added `a2actl serve`, so a long-lived server and one-shot `a2actl` commands can now share a store.
- #1115 (open), "fix(cli): read an uninitialized agent registry as empty": a different CLI and a different defect.
- I searched open and closed issues and PRs and found no report of this.

---

## Our notes (not part of the issue)

- Tracked by: `tests/canaries/test_a2a_jobs.py::test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` (bug B5 in the design doc; that canary covers U2 and U3 together).
- Repro file: `docs/upstream/repro/u3_readonly_cli_recovery.py`. Run from the project root with `uv run python docs/upstream/repro/u3_readonly_cli_recovery.py`. The script above is that file, byte for byte.
- The five-command table comes from a scratch script, not from the repro file. Its output:

  ```
  a2actl agents list                                        exit=0 job before=RUNNING after=FAILED error=STALE_JOB
  a2actl errors                                             exit=0 job before=RUNNING after=FAILED error=STALE_JOB
  a2actl trace no-such-trace                                exit=0 job before=RUNNING after=FAILED error=STALE_JOB
  a2actl job status <task_id of another, finished job>      exit=0 job before=RUNNING after=FAILED error=STALE_JOB
  a2actl storage --help                                     exit=0 job before=RUNNING after=RUNNING error=None
  ```

- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "recover_stale_jobs", "STALE_JOB", "a2a cli agents list": no results. "a2actl": #552 only. "A2ARuntime": #489 only (audit time filters). No existing report.
- An earlier, timing-based version of this repro was flaky: when the CLI subprocess took more than a second to start, the job had already finished. The version here blocks the handler on an event and passed 3 of 3 concurrent stress runs.
- File after U2 and link the two.
