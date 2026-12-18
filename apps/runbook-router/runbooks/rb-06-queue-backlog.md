---
name: rb-06-queue-backlog
description: Recover a queue whose consumers stopped processing.
status: verified
risk: low
tags: [queue, rabbitmq, oncall]
keywords: [큐, queue, backlog, consumer, rabbitmq, dlq, 지연]
version: 1
verification:
  - consumer count is back to the normal replica count
  - queue depth decreases steadily for 15 minutes
  - no message older than two minutes remains queued
---

<!--marker:RB-06S-->

## Summary

Queue backlog with stalled consumers. Recover a queue whose consumers stopped processing.

## When to use

Use when queue depth grows for more than 15 minutes and consumer count reads zero or the processing rate collapses.

## Triage (first 5 minutes)

When the queue keeps growing and consumers show 0, assume the worker pool is down and restart the workers before touching the queue.

Read the consumer count per queue and the last heartbeat from the worker deployment.

Check the worker logs for an OOM kill or a crash loop at the moment the consumers dropped.

## Fixes

Scale the worker deployment back to its normal replica count and confirm consumers register again.

If one message poisons the consumer, move that message to `payments.webhook.dlq` after copying its body into the incident channel.

Watch the depth decrease steadily for 15 minutes; a flat line means the worker is still not consuming.


## Guardrails

- Do not purge `payments.webhook.dlq` or any production queue; purging needs the queue owner approval and deletes payment events with no copy.
- Resetting the consumer offset to latest silently drops the whole backlog.

## Verification

- consumer count is back to the normal replica count
- queue depth decreases steadily for 15 minutes
- no message older than two minutes remains queued

<!--marker:RB-06E-->
