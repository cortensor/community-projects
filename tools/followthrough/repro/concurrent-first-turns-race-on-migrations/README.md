# Concurrent first turns on a fresh SQLite home race on its migrations

**Version:** openminion 0.1.27 (first seen on 0.1.23) · Python 3.12 · Linux

**Upstream:** [#1223](https://github.com/openminion/openminion/issues/1223) (filed 16 December 2026; open; maintainer replied on 17 December). Fix proposed in [#1271](https://github.com/openminion/openminion/pull/1271) (opened 17 December 2026; changes requested on 18 December; revised without a process lock or retry, now a draft: the module Alembic upgrades still race and wait for a maintainer decision; not merged)

## Steps

Each round uses a fresh OpenMinion home; three rounds of four threads per case.

1. One new `APIRuntime`, four `Agent`s on it, four first turns at once.
2. Four threads each build an `APIRuntime` on the same new SQLite file at once, then run one turn.
3. Controls: case 1 after one warm-up turn; in case 2 each thread holds one lock from building its
   runtime to the end of its first turn, so no two start-ups overlap.

`uv run python repro/concurrent-first-turns-race-on-migrations/repro.py` runs all four against a
local stand-in for the Messages API that answers at once. Exit 0 = a raced case failed and both
controls completed every turn; 1 = no failure seen in these rounds; 2 = a control failed.

## What the controls show

The controls run the same turns on the same fresh home; only the overlap is removed. If they complete
every turn while the raced cases fail, the failure comes from start-ups overlapping, not from the turn,
the stand-in model or the machine. A first turn can still run migrations, so the case 2 control locks
the build and the first turn together; a lock around the build alone leaves first turns overlapping.

Each round runs in its own child process with its own temporary folder, so a round that crashes the
interpreter counts as one failure of its case (`round process crashed (signal 11)`) and the controls
after it still run. A round that has not finished after 900 s is stopped and counted the same way.

A failed control (exit 2) means the script did not isolate the race on that run: read its error before
reading the raced counts. On a busy machine the raced counts change, but the race should not vanish.
`under_load.py --runs 10` runs the script ten times while busy-loop processes keep every CPU occupied
and prints each run's counts and exit code.

## Expected

All turns complete, or a second starter waits for the first one's migrations.

## Actual

Some turns and builds fail with `sqlite3.IntegrityError: UNIQUE constraint failed: migrations.version`,
`duplicate column name: ...`, or `MigrationError: Migration vN (...) failed`. On 18 December 2026 the
case with runtimes built at once also ended with `database is locked`, `database disk image is
malformed`, or the Python process crashing with signal 11 (a segmentation fault). Both controls complete every turn. The race is timing-dependent, so the counts change from run to run; the numbers from the
last run are in `docs/TEST-RESULTS.md`.

This is a start-up question, not the shared-runtime lock in
[`shared-runtime-turns-run-one-at-a-time`](../shared-runtime-turns-run-one-at-a-time/README.md).

## Safe evidence

No key, no network beyond 127.0.0.1; every temporary home is deleted on exit.

## In Follow-Through

Reader runtimes are built one after another, and each has its own SQLite file
(`src/followthrough/agents.py`, ADR 0004 and ADR 0010), so a sweep never starts on a shared fresh file.
