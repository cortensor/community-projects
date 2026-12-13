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
- Release-note drafting from merged PRs through a second typed tool
  (`submit_release_notes`); bounded `subagent()` duplicate auditor;
  approval-gated `propose_label` (never writes to GitHub).
- Ten deterministic probes over nine building blocks; six confirmed-bug verdicts
  covering six distinct defects on 0.1.22/0.1.24, three of them still reproducing on
  0.1.25 and 0.1.26 (the two channel findings were fixed upstream in 0.1.25). Every
  run records the release it came from.
- 23 offline tests, a recorded free-tier run, raw request/response evidence, a
  threat model (`docs/SECURITY.md`) and a 1 min 32 s demo video
  (`demo/issue-radar-demo.mp4`).

## Unreleased

- Lean runtime profile (no freshness/judge/reflect) once the SDK exposes one.
- Verified Cortensor Portal / Gemma4 run.
- 2026-12-03: re-verified on openminion 0.1.25; re-scoped P07 from "defect" to "rough
  edge" after measuring a real turn (the runtime repairs the injected control key), and
  corrected the probe harness so a version change cannot produce a false verdict.
- 2026-12-13: re-verified on openminion 0.1.26 (23 tests, same ten verdicts as 0.1.25);
  demo re-rendered from the same recorded run with the 0.1.26 probe panel and the current
  test count.
