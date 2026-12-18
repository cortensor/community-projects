---
name: rb-17-sms-quota
description: Handle SMS delivery failures when the provider quota is reached.
status: verified
risk: low
tags: [sms, quota, provider]
keywords: [SMS, 문자, quota, provider, 발송]
version: 1
verification:
  - a test SMS is delivered
  - quota usage is below 70 percent
---

<!--marker:RB-17S-->

## Summary

SMS provider quota. Handle SMS delivery failures when the provider quota is reached.

## When to use

Use when SMS sends fail with a quota or throttling error.

## Triage (first 5 minutes)

Read the provider dashboard for the current quota usage and the failure code.

Check whether an authentication flow is retrying and burning quota.

## Fixes

Raise the quota with the provider account owner, or fail over to the secondary provider.

Throttle non-critical notification traffic first.


## Guardrails

- Sending to purchased lists is not permitted; it risks the account.

## Verification

- a test SMS is delivered
- quota usage is below 70 percent

<!--marker:RB-17E-->
