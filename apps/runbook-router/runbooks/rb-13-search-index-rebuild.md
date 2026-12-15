---
name: rb-13-search-index-rebuild
description: Rebuild a stale or corrupted search index.
status: verified
risk: low
tags: [search, index, batch]
keywords: [검색, 색인, search, index, rebuild]
version: 1
verification:
  - document counts match within one percent
  - the sample query set passes
  - the alias points at the new generation
---

<!--marker:RB-13S-->

## Summary

Search index rebuild. Rebuild a stale or corrupted search index.

## When to use

Use when search results miss documents that exist, or the index reports corruption.

## Triage (first 5 minutes)

Compare document counts between the source table and the index.

Check the indexer lag and the last successful checkpoint.

## Fixes

Rebuild the index into a new generation and switch the alias after validation.

Run the sample query set against the new generation before switching.


## Guardrails

- Rebuilding in place is not permitted; always build a new generation.

## Verification

- document counts match within one percent
- the sample query set passes
- the alias points at the new generation

<!--marker:RB-13E-->
