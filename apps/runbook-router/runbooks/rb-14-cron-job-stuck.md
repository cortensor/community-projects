---
name: rb-14-cron-job-stuck
description: Handle a cron job that is stuck or overlapping with itself.
status: verified
risk: low
tags: [cron, scheduler, batch]
keywords: [크론, cron, 스케줄러, stuck, overlap]
version: 1
verification:
  - the next scheduled run starts on time
  - no overlapping run in the scheduler history
---

<!--marker:RB-14S-->

## Summary

Cron job stuck or overlapping. Handle a cron job that is stuck or overlapping with itself.

## When to use

Use when a scheduled job runs longer than its interval or a lock prevents the next run from starting.

## Triage (first 5 minutes)

Read the scheduler history and confirm whether the previous run is still active.

Check the lock table for a stale lock left by a killed process.

## Fixes

Release the stale lock only after confirming the process is gone.

Pause the schedule while the job is running manually.


## Guardrails

- Killing a job with `kill -9` is not permitted while it holds a lock; use its own stop command.

## Verification

- the next scheduled run starts on time
- no overlapping run in the scheduler history

<!--marker:RB-14E-->
