---
name: rb-03-deploy-rollback
description: Roll back a deployment that changed error behaviour, and keep schema changes reversible.
status: verified
risk: low
tags: [deploy, oncall, kubernetes]
keywords: [배포, 롤백, deploy, rollback, roll back, revert, kubectl, canary, release, error rate]
version: 1
verification:
  - error rate matches the pre-deploy baseline for ten minutes
  - the running revision is the previous one in `kubectl get deployment`
  - no migration is left half-applied
---

<!--marker:RB-03S-->

## Summary

Roll back a bad deployment. Roll back a deployment that changed error behaviour, and keep schema changes reversible.

## When to use

Use when the error rate or latency changes within an hour of a deployment and the change correlates with the deploy timeline.

## Triage (first 5 minutes)

Match the error onset to the deployment timeline and confirm the running revision with `kubectl rollout history deployment/api -n prod`.

Read the diff of the current release against the previous one; configuration changes cause most post-deploy regressions.

Check whether the canary gate passed or was overridden before the rollout completed.

## Rollback steps

When the error rate tripled after a deploy, roll back first with `kubectl rollout undo deployment/api -n prod` and confirm the running revision with `kubectl rollout history deployment/api -n prod`.

Watch the error rate for ten minutes before investigating the cause; the rollback is the mitigation, not the fix.

Write the revision ids, the onset time and the rollback time into the incident channel.


1. Freeze further deploys to the namespace until the incident is closed.
2. Do not force-push the release tag; cut a revert commit instead so the history stays auditable.

## Migration guardrail

A column that is being retired ships in two releases: release N stops writing to the old shape, release N+1 removes it, because dropping the column in the release that stops writing it makes the rollback impossible.


## Guardrails

- Rollbacks are always allowed on-call; forward fixes are not, unless the release contains no schema change.

## Verification

- error rate matches the pre-deploy baseline for ten minutes
- the running revision is the previous one in `kubectl get deployment`
- no migration is left half-applied

<!--marker:RB-03E-->
