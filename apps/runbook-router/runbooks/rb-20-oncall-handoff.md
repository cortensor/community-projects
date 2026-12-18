---
name: rb-20-oncall-handoff
description: Run a clean handover between on-call engineers.
status: verified
risk: low
tags: [oncall, process]
keywords: [인수인계, handoff, oncall, 교대]
version: 1
verification:
  - every open incident has an owner and a next check time
  - the handover note is in the incident channel
---

<!--marker:RB-20S-->

## Summary

On-call handoff checklist. Run a clean handover between on-call engineers.

## When to use

Use at the start and end of every on-call shift, or when handing an open incident to another engineer.

## Triage (first 5 minutes)

Walk the open incident list and read the latest status line for each one out loud.

Confirm the owner and due time of every open action item.

## Handoff steps

Review alerts from the last eight hours, including the ones that resolved without action.

List scheduled maintenance and deploys inside the next shift.

Record the handover with names, times and the next check in the incident channel.


## Guardrails

- A handover without a written record is not a handover.

## Verification

- every open incident has an owner and a next check time
- the handover note is in the incident channel

<!--marker:RB-20E-->
