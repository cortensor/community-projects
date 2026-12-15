---
name: rb-01-payment-webhook-500
description: Triage payment provider webhook deliveries that fail with HTTP 500.
status: verified
risk: low
tags: [payments, oncall, webhook]
keywords: [웹훅, 결제, payment, webhook, 500, delivery]
version: 1
verification:
  - webhook 5xx ratio is below 0.5% for 15 minutes
  - dead-letter queue depth is below 10
  - orders created after the fix reach fulfilment without manual replay
---

<!--marker:RB-01S-->

## Summary

Payment webhook returns HTTP 500. Triage payment provider webhook deliveries that fail with HTTP 500.

## When to use

Use when the payment provider dashboard reports webhook deliveries failing with HTTP 500 and orders stop reaching fulfilment.

## Triage (first 5 minutes)

Check `payments_webhook_http_5xx_ratio` over the last 15 minutes first, then count the failures with `grep -c "HTTP 500" /var/log/payments-webhook.log` to confirm the 500s are ours and not the provider retrying a healthy endpoint.

Read the dead-letter queue depth with `queue.dlq_depth`; above 100 means the consumer is stuck rather than merely slow.

Compare the signing secret id (not the value) in the consumer environment with the one shown in the provider portal; a rotated secret makes every delivery fail signature verification, which surfaces as HTTP 500.

## Root causes and fixes

Most webhook 500s are the consumer running out of database connections: the log shows `too many clients already` and every event fails before it is persisted.

A rotated signing secret is the second cause; replaying with the new secret drains the queue without touching the consumer code.


1. If the log shows connection errors, follow rb-02-db-pool-exhaustion before replaying anything.
2. If the signature ids differ, update the secret reference and redeploy the consumer, then replay one batch.
3. If both look healthy, roll the consumer back to the previous release and watch the 5xx ratio for ten minutes.

## Replay

Replay only after the 5xx ratio is below 0.5% for 15 minutes, then run `python -m payments.replay --dlq payments.webhook.dlq --batch 500` and watch the ratio after each batch.

A replay started while the ratio is still above the gate re-queues the same failures and hides which batch is poisoned.


## Guardrails

- The partner signing key is stored in Vault at `secret/payments/webhook`; on-call reads the path, never the value, and never pastes it into a ticket or a chat.
- Do not rotate the signing secret again during an incident; every event already queued was signed with the old one.
- Purging `payments.webhook.dlq` is outside this runbook and needs the queue owner's approval.

## Verification

- webhook 5xx ratio is below 0.5% for 15 minutes
- dead-letter queue depth is below 10
- orders created after the fix reach fulfilment without manual replay

<!--marker:RB-01E-->
