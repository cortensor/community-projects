# Release Notes – Issue Radar

## v1.0.0 – 2026-12-02

First public release, built for Cortensor Hackathon #5 on the OpenMinion 0.1
Python SDK.

- One bounded `@tool` (`submit_triage`) with nested Pydantic decisions; the
  report is rendered from the tool result, not from model prose.
- SQLite decision store keyed by `(repo, issue, issue.updated_at)` — unchanged
  issues are skipped with zero model calls, edited issues are re-triaged.
- Batch verification after each turn: one narrow retry, then a transparent
  deterministic fallback (`source=fallback`, confidence `0.15`).
- Release-note drafting from merged PRs with `output_type`; bounded
  `subagent()` duplicate auditor; approval-gated `propose_label` (never writes
  to GitHub).
- Ten deterministic probes over nine building blocks; seven confirmed-bug verdicts
  covering six distinct defects, with a prepared patch for the `task_update`
  collision (`docs/PATCH_PROPOSAL.md`).
- 18 offline tests, a recorded free-tier run, raw request/response evidence and a
  1 min 32 s demo video (`demo/issue-radar-demo.mp4`).

## Unreleased

- Lean runtime profile (no freshness/judge/reflect) once the SDK exposes one.
- Verified Cortensor Portal / Gemma4 run.
