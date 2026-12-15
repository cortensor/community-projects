---
name: rb-15-feature-flag-kill-switch
description: Turn off a feature with the flag kill switch during an incident.
status: verified
risk: low
tags: [feature-flag, oncall]
keywords: [피처 플래그, flag, kill switch, 기능 차단]
version: 1
verification:
  - the flag reads disabled for a test user
  - the error rate returns to baseline
---

<!--marker:RB-15S-->

## Summary

Feature flag kill switch. Turn off a feature with the flag kill switch during an incident.

## When to use

Use when a newly enabled feature degrades production and the flag is the fastest mitigation.

## Triage (first 5 minutes)

Confirm the flag is evaluated for the affected users and not cached in the client.

Check the flag change history against the error onset.

## Fixes

Disable the flag for all users and watch the error rate for ten minutes.

Record the flag key and previous value in the incident channel.


## Guardrails

- Deleting a flag is not permitted during an incident; disable it and clean up after the postmortem.

## Verification

- the flag reads disabled for a test user
- the error rate returns to baseline

<!--marker:RB-15E-->
