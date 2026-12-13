---
name: gauntlet-triage
description: Turn one failed Gauntlet probe into a deduplicated, maintainer-ready OpenMinion bug report.
tools: [get_probe_failure, search_known_issues, read_sdk_source, save_bug_draft]
tags: [triage, bug-report, openminion, qa]
applies_to: [failed probe triage, duplicate detection, bug report drafting]
preflight: [get_probe_failure, search_known_issues]
stop_conditions: [probe passed on retry, failure caused by missing credentials, duplicate already filed with same root cause]
version: 1
---

## Purpose

Gauntlet triage. Use this skill when a Gauntlet probe failed or errored and someone needs to
decide what it means.

## Recipe

1. Read the failure with `get_probe_failure`. Note the expected and actual
   values, the provider, the model and the OpenMinion version.
2. Search existing reports with `search_known_issues` using two or three
   different phrasings: the symptom, the API name and the component.
3. If the failure names an SDK function, read it with `read_sdk_source` before
   guessing at a cause. Quote file paths, not line numbers.
4. Classify the failure as exactly one of:
   - `known_issue`: an open or closed issue describes the same root cause.
   - `new_bug`: OpenMinion behaves differently from its documented contract.
   - `provider_limit`: the model or provider caused it (rate limit, weak tool
     calling, empty response). Say which provider.
   - `flaky`: the same probe passed on another run with the same target.
   - `expected`: the probe's expectation is wrong for this version.
5. Only for `new_bug`, draft a report with environment, numbered reproduction
   steps, expected behavior, actual behavior and impact. Keep secrets, keys and
   personal paths out of it.
6. Ask before saving: `save_bug_draft` writes a file and needs approval.

## Rules

- Never claim a cause you did not read in source or evidence.
- A duplicate is only a duplicate if the root cause matches, not the keyword.
- Prefer one precise report over a list of guesses.
