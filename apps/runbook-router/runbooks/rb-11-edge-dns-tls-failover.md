---
name: rb-11-edge-dns-tls-failover
description: Fail over edge traffic when DNS points at the wrong pool or the edge certificate is wrong.
status: verified
risk: low
tags: [dns, edge, failover]
keywords: [DNS, 엣지, edge, failover, dig, load balancer, 풀]
version: 1
verification:
  - every resolver returns the healthy pool
  - the served certificate matches the pool
  - error rate at the edge is back to baseline
---

<!--marker:RB-11S-->

## Summary

Edge DNS and TLS failover. Fail over edge traffic when DNS points at the wrong pool or the edge certificate is wrong.

## When to use

Use when the edge resolves to the wrong pool, returns the wrong certificate, or a region fails health checks.

## Triage (first 5 minutes)

Run `dig +short api.example.com` first to see which pool the edge resolves to, then confirm the certificate served from that pool.

Compare the answer with the intended pool in the edge configuration for the current region.

Check the health-check status of every pool before changing DNS.

## Failover steps

Shift the weighted record to the healthy pool in 10 percent steps and watch the error rate after each step.

Do not set TTL to zero during an incident; it multiplies query volume.

After the shift, confirm the served certificate belongs to the pool now receiving traffic.


## Guardrails

- Manual DNS edits need a change ticket; during an active incident the incident commander may approve the shift verbally on the bridge.

## Verification

- every resolver returns the healthy pool
- the served certificate matches the pool
- error rate at the edge is back to baseline

<!--marker:RB-11E-->
