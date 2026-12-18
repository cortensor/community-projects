---
name: rb-04-api-latency-rate-limit
description: Handle a latency regression caused by a partner returning 429.
status: verified
risk: low
tags: [latency, api, rate-limit]
keywords: [지연, latency, p99, 429, rate limit, backoff, timeout]
version: 1
verification:
  - partner 429 rate below 1 percent
  - p99 back under the SLO for 15 minutes
  - retry ratio below 0.1
---

<!--marker:RB-04S-->

## Summary

API latency regression and partner rate limiting. Handle a latency regression caused by a partner returning 429.

## When to use

Use when p99 latency rises without a matching error-rate change, or when a partner starts returning 429.

## Triage (first 5 minutes)

Split p99 by span: gateway, service, partner call and database, and compare with the same hour yesterday.

Read the partner response codes; a rising 429 rate means the partner, not the database, is the bottleneck.

Check whether retries are amplifying load: retry count divided by request count above 0.2 is a retry storm.

## Fixes

Add backoff with jitter to the partner client and cap 5s at the retry budget so a slow partner cannot pin worker threads.

Do not raise the timeout; it converts a fast failure into a slow one and increases the queue depth.


1. Set the retry budget to 3 attempts with jitter starting at 200ms.
2. Move non-critical partner calls to the async queue.
3. Re-measure p99 after ten minutes.


## Guardrails

- Caching partner responses for writes is not permitted; only read endpoints may be cached.

## Verification

- partner 429 rate below 1 percent
- p99 back under the SLO for 15 minutes
- retry ratio below 0.1

<!--marker:RB-04E-->
