---
name: rb-08-report-export-job-failure
description: Recover a nightly export job that produced no files.
status: verified
risk: low
tags: [reporting, batch, oncall]
keywords: [리포트, export, 보고서, 배치, job, 디스크]
version: 1
verification:
  - the export for the missed date exists and the file count matches the previous run
  - the export volume is below 80 percent full
  - no job error in the next scheduled run
---

<!--marker:RB-08S-->

## Summary

Nightly report export job failed. Recover a nightly export job that produced no files.

## When to use

Use when the nightly export produced no files, exited non-zero, or the output volume is filling up.

## Triage (first 5 minutes)

Read the job log and identify the failing stage: query, render or upload.

Check free space on the export volume with `df -h /exports`; above 80 percent full the job stops writing midway.

Confirm the database account used by the job has not expired.

## Fixes

When the export volume is above 80 percent full and the job produced no files, delete exports older than 14 days, then re-run the job with `python -m reporting.export --from-date <date>` for the missed date.

Lower the retention on the export volume to 14 days so the next run has room.

Confirm the output file count matches the previous successful run.


## Guardrails

- Customer email addresses must not be exported to a CSV for notification; customer data goes through the support tool, and exporting personal data from this job is not permitted.
- Invoice template changes and PDF font rendering are not covered by this runbook; raise them with the reporting team.

## Verification

- the export for the missed date exists and the file count matches the previous run
- the export volume is below 80 percent full
- no job error in the next scheduled run

<!--marker:RB-08E-->
