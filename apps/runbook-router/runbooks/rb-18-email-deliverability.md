---
name: rb-18-email-deliverability
description: Fix a drop in transactional email delivery.
status: verified
risk: low
tags: [email, deliverability]
keywords: [이메일, 발송, deliverability, spf, dkim, dmarc, bounce]
version: 1
verification:
  - bounce rate below 2 percent
  - the seed mailbox receives the test message in the inbox
---

<!--marker:RB-18S-->

## Summary

Email deliverability drop. Fix a drop in transactional email delivery.

## When to use

Use when the bounce or complaint rate rises and recipients report email landing in spam.

## Triage (first 5 minutes)

Read the bounce and complaint rates for the last 24 hours.

Check SPF, DKIM and DMARC alignment with a test message to a seed mailbox.

## Fixes

Pause the noisiest campaign stream and keep transactional streams running.

Ask the provider to review the sending IP reputation before switching IPs.


## Guardrails

- Removing DMARC to fix alignment invites spoofing of the domain.

## Verification

- bounce rate below 2 percent
- the seed mailbox receives the test message in the inbox

<!--marker:RB-18E-->
