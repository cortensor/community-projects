---
name: rb-19-mobile-crash-spike
description: Diagnose a crash spike in the mobile application.
status: verified
risk: low
tags: [mobile, crash, release]
keywords: [앱, 크래시, crash, mobile, 스파이크]
version: 1
verification:
  - crash-free sessions return to the previous baseline
  - the halted version is below 5 percent of sessions
---

<!--marker:RB-19S-->

## Summary

Mobile app crash spike. Diagnose a crash spike in the mobile application.

## When to use

Use when the crash-free session rate drops after a release.

## Triage (first 5 minutes)

Group crashes by app version and device model; a single version points at the release.

Read the top stack trace and check whether a server response shape changed.

## Fixes

Halt the staged rollout of the affected version.

Ship a hotfix or roll the server response back to the previous shape.


## Guardrails

- Disabling crash reporting for the version is not permitted; the data is needed for the fix.

## Verification

- crash-free sessions return to the previous baseline
- the halted version is below 5 percent of sessions

<!--marker:RB-19E-->
