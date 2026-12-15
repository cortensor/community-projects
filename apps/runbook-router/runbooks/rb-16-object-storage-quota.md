---
name: rb-16-object-storage-quota
description: Handle an object storage bucket that reached its quota.
status: verified
risk: low
tags: [storage, quota, s3]
keywords: [스토리지, 버킷, quota, object storage, s3, 용량]
version: 1
verification:
  - uploads succeed from a test client
  - bucket usage is below 85 percent of quota
---

<!--marker:RB-16S-->

## Summary

Object storage quota reached. Handle an object storage bucket that reached its quota.

## When to use

Use when uploads fail with a quota or insufficient-storage error from the object store.

## Triage (first 5 minutes)

Read the bucket size by prefix to find the fastest growing prefix.

Check lifecycle rules; an expired rule that stopped running explains most quiet growth.

## Fixes

Raise the quota with the platform team or apply the lifecycle rule to the cold prefix.

Never delete objects that a retention policy covers.


## Guardrails

- Deleting objects under legal retention is not permitted.

## Verification

- uploads succeed from a test client
- bucket usage is below 85 percent of quota

<!--marker:RB-16E-->
