---
name: cortensor-audit
description: Audit a Cortensor Hackathon #5 / OpenMinion 0.1 repository for SDK compliance, secret hygiene, reproducibility, and submission readiness.
---

# Skill: Cortensor Hackathon #5 Audit

## Goal

Produce a structured, evidence-backed `AuditReport` verifying that a target repository uses the OpenMinion 0.1 Python SDK cleanly, leaks no credentials, includes reproducible setup/run docs, and passes smoke tests.

## Procedure

1. Run `inspect_repo_tree` on `repo_path` to verify README, pyproject/requirements, tests, and hackathon notes (`BUILDING_BLOCKS_TESTED`, `WHAT_WE_LEARNED`).
2. Run `inspect_git_diff` to focus on recent changes when reviewing a PR.
3. Run `scan_secrets` to detect any hardcoded API keys or private key headers.
4. Run `check_openminion_compliance` to verify imports remain on `openminion`, `openminion.api`, or `openminion.tools` and README includes setup/run steps.
5. Run `run_repo_tests` if a test suite exists.
6. Return a strict `AuditReport` JSON verdict (`PASS`, `NEEDS_CHANGES`, or `BLOCK`).

## Guardrails

1. Never claim a file, secret hit, or test result without calling the corresponding read-only tool first.
2. Never print or repeat raw secret literals; cite only file path, line, and redacted match.
3. Keep all file writes behind `write_audit_report`, which requires explicit operator approval.
