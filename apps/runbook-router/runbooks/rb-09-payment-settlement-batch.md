---
name: rb-09-payment-settlement-batch
description: Run and re-run the daily settlement batch that produces the payout file.
status: verified
risk: low
tags: [payments, settlement, batch]
keywords: [정산, settlement, payout, 배치, 지급, batch]
version: 1
verification:
  - settlement status is complete for the date
  - the payout file row count matches the merchant count
  - finance has confirmed receipt of the file
---

<!--marker:RB-09S-->

## Summary

Daily payment settlement batch. Run and re-run the daily settlement batch that produces the payout file.

## When to use

Use when the daily settlement has not finished by its deadline, or the payout file was not produced.

## Triage (first 5 minutes)

Read the settlement job status and the last successful run date from the batch dashboard.

Confirm `payout_file_sent` for the date in question before planning any re-run.

Check whether the batch is still running; a second run alongside the first duplicates payouts.

## Fixes

Re-run the missing date with `python -m settlement.run --date 2026-12-12` only while `payout_file_sent=false`, then verify the payout file row count against the merchant count.

If the job is still running, wait for it to finish instead of starting a second one.

Record the re-run command and the file checksum in the finance channel.

## Not covered

Reversals and refund batches are not covered by this runbook; refunds, chargebacks and reversals are handled by the finance team in the provider portal.

A re-run after `payout_file_sent=true` pays every merchant twice and needs finance sign-off before anything is started.


## Guardrails

- Settlement runs are single-flight: never start a second run while the first is still active.
- The payout file is the only artefact finance reconciles against; record its checksum in the finance channel after every run.

## Verification

- settlement status is complete for the date
- the payout file row count matches the merchant count
- finance has confirmed receipt of the file

<!--marker:RB-09E-->
