---
name: rb-12-cdn-cache-purge
description: Purge CDN objects after a bad asset release.
status: verified
risk: low
tags: [cdn, cache, release]
keywords: [CDN, 캐시, purge, asset, 퍼지]
version: 1
verification:
  - the purged objects serve the new content in two regions
  - origin load is within its normal range
---

<!--marker:RB-12S-->

## Summary

CDN cache purge. Purge CDN objects after a bad asset release.

## When to use

Use when a release shipped a bad static asset and users still receive the cached version.

## Triage (first 5 minutes)

Confirm the stale object with a cache-busting query string before purging anything.

Check the cache key policy; a misconfigured key explains most stale-object reports.

## Fixes

Purge the exact object paths, not the whole distribution.

Verify from two regions that the new object is served.


## Guardrails

- A full-distribution purge is not permitted during business hours; it shifts origin load and can cause an outage.

## Verification

- the purged objects serve the new content in two regions
- origin load is within its normal range

<!--marker:RB-12E-->
