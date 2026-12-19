# U6: draft issue for openminion/openminion

Status: drafted, not filed. Type: enhancement.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** a2a: no read-only message type; reading state from another agent needs a `call` with a fresh idempotency key, and each read leaves a stored row

---

## Summary

The only message types that reach a handler are `call` and `job.start`, and both require an idempotency key (`validate_envelope_contract`, `modules/a2a/models.py`, line 68). A handler that just returns current state, such as a status or a balance, has to be reached with `call`. Reusing a key returns the first cached answer, so every read needs a new key, and every new key leaves a row in `idempotency_keys` that holds a copy of the response and is never deleted.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64)
- Also on `dev` at `fb0095b2`: `modules/a2a/runtime.py`, `modules/a2a/models.py` and `modules/a2a/storage/store.py` there are byte-identical to the 0.1.27 wheel.

## Reproduction

No network. SQLite state store in a temp directory, row counts read with plain `sqlite3`. Save as `u6_reads_leave_rows.py` and run `python u6_reads_leave_rows.py`.

```python
# Reading state over A2A needs a `call`: every read needs a fresh idempotency key and leaves a row.
import sqlite3
import tempfile

from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage import MemoryAuditStore, SQLiteStateStore

READ = dict(from_agent="client", to_agent="worker", to_capability=None, method="work.status")
state = {"progress": 10}


def read(runtime, key):
    return runtime.call(Envelope.new(**READ, type="call", idempotency_key=key)).params


def rows(db):
    sql = "SELECT COUNT(*), SUM(LENGTH(result_inline_json)) FROM idempotency_keys"
    count, stored = sqlite3.connect(db).execute(sql).fetchone()
    return f"rows={count} stored_result_bytes={stored}"


with tempfile.TemporaryDirectory() as tmp:
    db = f"{tmp}/state.db"
    runtime = A2ARuntime(state_store=SQLiteStateStore(db), audit_store=MemoryAuditStore())
    runtime.register_agent("worker", ["work."], lambda envelope: dict(state))
    try:
        read(runtime, "")
    except A2AError as exc:
        print("read without a key ->", exc)
    print("read, key r1       ->", read(runtime, "r1"))
    state["progress"] = 90
    print("read, key r1 again ->", read(runtime, "r1"))
    print("read, key r2       ->", read(runtime, "r2"))
    print("idempotency_keys after 2 fresh-key reads:", rows(db))
    for n in range(1000):
        read(runtime, f"poll-{n}")
    print("idempotency_keys after 1000 more reads:  ", rows(db))
```

## Output

```
read without a key -> INVALID_ARGUMENT: idempotency_key is required for call and job.start
read, key r1       -> {'ok': True, 'status': 'SUCCESS', 'cached': False, 'data': {'progress': 10}}
read, key r1 again -> {'ok': True, 'status': 'SUCCESS', 'cached': True, 'data': {'progress': 10}}
read, key r2       -> {'ok': True, 'status': 'SUCCESS', 'cached': False, 'data': {'progress': 90}}
idempotency_keys after 2 fresh-key reads: rows=2 stored_result_bytes=32
idempotency_keys after 1000 more reads:   rows=1002 stored_result_bytes=16032
```

The state changed from 10 to 90 between the second and third lines; the read that reused `r1` still returned 10.

Size on disk for the same 16-byte response, measured after a WAL checkpoint:

| Reads | Rows | Main database file | `idempotency_keys` table and index |
| --- | --- | --- | --- |
| 0 | 0 | 45,056 bytes | 8,192 bytes |
| 1,000 | 1,000 | 344,064 bytes | 307,200 bytes |
| 10,000 | 10,000 | 3,043,328 bytes | 3,006,464 bytes |

That is about 300 bytes per read. With `SQLiteAuditStore`, the same 10,000 reads also wrote 20,000 `audit_records` rows. Audit records have a retention setting (`retention_days`, default 14). Idempotency rows do not: there is no `DELETE FROM idempotency_keys` anywhere in `modules/a2a`.

## Expected and actual

Expected: a way to ask another agent for current state that needs no idempotency key and stores nothing per request.

Actual: reads go through `call`. A caller either sends a new key per read and grows the table without bound, or reuses keys and gets stale answers. `job_status` needs no key, but it only returns the runtime's own job record and never reaches a handler.

## Impact

An agent that polls another agent's state once a second adds 86,400 rows and about 26 MB a day to the state database at the measured rate, and nothing ever removes them. The alternative, a key per time bucket, trades growth for staleness inside the bucket. Either way the caller has to design a key scheme for requests that have no side effects to protect.

## Proposed change

Add a read-only message type, for example `query`:

- No idempotency key. The handler runs on every request. Nothing is written to `idempotency_keys`.
- Policy and audit apply as they do for `call`.
- Handlers opt in, for example `register_agent(..., query_handler=...)` or a per-method read-only declaration, so a method with side effects cannot be reached without a key.

The pieces it touches: `MESSAGE_TYPES` and `validate_envelope_contract` in `models.py`, a new entry point beside `A2ARuntime.call` (`runtime.py`, line 131) that skips `_reserve_call` (line 680), and one HTTP route beside `/a2a/call`.

A smaller change that fixes the growth but not the key requirement: a retention setting for `idempotency_keys`, as the audit store already has.

## Related

- #670 (merged 2026-11-06), "fix(a2a): bind call replays to sender and arguments": defines the current key scope and conflict rule for calls.
- #509 (merged 2026-11-01), "fix(a2a): honor since_ts/until_ts in memory audit store": audit queries, not handler reads.
- I searched open and closed issues and PRs and found no request for this.

---

## Our notes (not part of the issue)

- Tracked by: `test_u6_a_read_needs_a_key_and_a_key_used_again_returns_the_old_answer` and `test_u6_every_read_leaves_a_stored_row_that_nothing_removes` in `tests/canaries/test_a2a_reads.py`, which run the repro and read what it prints.
- Repro file: `docs/upstream/repro/u6_reads_leave_rows.py`. Run from the project root with `uv run python docs/upstream/repro/u6_reads_leave_rows.py`. The script above is that file, byte for byte.
- The size table comes from a scratch script, not from the repro file. Its output:

  ```
  reads=0: rows=0 main db bytes=45056 idempotency table+index bytes=8192
  reads=1000: rows=1000 main db bytes=344064 idempotency table+index bytes=307200
  reads=10000: rows=10000 main db bytes=3043328 idempotency table+index bytes=3006464
  ```

- The 26 MB a day figure is arithmetic on the measured rate (86,400 reads at about 300 bytes), not a measurement. A 100,000 read run was started and abandoned because it took too long; 10,000 is the largest measured.
- The 20,000 audit rows figure is from a second scratch script that used `SQLiteAuditStore` for 10,000 reads and printed `audit table audit_records 20000`.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "a2a read-only": no results. "idempotency_keys" and "a2a retention": #446 only (Postgres migrations). "a2a query": #489 and #446, neither a read-only message type. No existing request.
- This is a new message type, so a design proposal comes before any PR. Lowest priority of the six A2A drafts.
