---
name: rb-10-release-gate-canary
description: Interpret canary results and decide whether to promote or abort.
status: verified
risk: low
tags: [deploy, canary, release]
keywords: [카나리, canary, release gate, promote, abort, 배포]
version: 1
verification:
  - the canary window completed with the expected traffic
  - the stable revision serves 100 percent of traffic after abort
  - the deployment revision matches the intended state
---

<!--marker:RB-10S-->

## Summary

Release gate and canary control. Interpret canary results and decide whether to promote or abort.

## When to use

Use when the release gate reports `canary_failed` or when a canary is running longer than its window.

## Triage (first 5 minutes)

Read the canary error budget: the gate fails when the canary error rate exceeds the baseline by more than the configured margin.

Check whether the canary analysed enough traffic; a gate that fails on ten requests is noise.

Compare the canary revision with the stable revision to see what actually changed.

## Guardrails

An aborted canary is not automatically a rollback; the deployment stays on the new revision until you explicitly roll it back.

Never override the gate without a second engineer watching the error rate.

## Promote or abort

Promote only when the canary error rate is within the margin for the full window.

Abort stops the rollout and shifts traffic back to the stable revision; rollback additionally returns the deployment object to the previous revision.


## Guardrails

- Gate overrides are logged and reviewed; they are not a routine operation.

## Verification

- the canary window completed with the expected traffic
- the stable revision serves 100 percent of traffic after abort
- the deployment revision matches the intended state

<!--marker:RB-10E-->
