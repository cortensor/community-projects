---
name: rb-02-db-pool-exhaustion
description: Recover an API that cannot get a database connection from the pool.
status: verified
risk: low
tags: [database, oncall, postgres]
keywords: [데이터베이스, 커넥션, 풀, connection, pool, postgres, too many clients]
version: 1
verification:
  - wait-queue length is zero for five minutes
  - p99 latency is back under the service SLO
  - no session idle in transaction older than ten minutes
---

<!--marker:RB-02S-->

## Summary

Database connection pool exhausted. Recover an API that cannot get a database connection from the pool.

## When to use

Use when requests fail with `too many clients already`, `connection pool exhausted`, or time out while waiting for a database connection.

## Triage (first 5 minutes)

When the log says `too many clients already` and pool usage is near the limit, run `SELECT state, count(*) FROM pg_stat_activity GROUP BY state ORDER BY 2 DESC;` first to see whether sessions are idle in transaction, waiting on a lock, or genuinely busy.

Read the pool metrics per instance: active, idle and wait-queue length.

Find the top statement by total time with `db.slow_queries --since 15m` and note which service issues it.

## Fixes

Cancel sessions idle in transaction for longer than ten minutes, oldest first, with `pg_cancel_backend(pid)`.

If the wait queue keeps growing, add one read replica and move reporting traffic to it.

Restart the instance whose pool is pinned only after the wait queue is drained.


## Guardrails

- Direct `DELETE`, `UPDATE` or `TRUNCATE` on payments tables is not permitted for on-call; it requires a change request from the DBA team and a named approver.
- Raising `max_connections` without finding the leaking client only moves the outage to the database host.
- A restart drops in-flight transactions; check the payment queue before restarting anything.

## Verification

- wait-queue length is zero for five minutes
- p99 latency is back under the service SLO
- no session idle in transaction older than ten minutes

<!--marker:RB-02E-->
