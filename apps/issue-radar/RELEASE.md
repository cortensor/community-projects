# Release Notes – Issue Radar

## v1.1.0 – 2026-12-19

Human approval gate, a single-file interactive dashboard, and the `openminion`
0.1.27 re-check.

- **Staged proposals + approval gate.** `submit_triage` no longer implies any write:
  it stages `label`, `reply_draft` and `send_reply` proposals in the store
  (`proposals` table). Three gated write tools — `apply_label`,
  `write_reply_draft`, `send_reply` — are `min_scope="WRITE_SAFE"` (`apply_label`
  also `dangerous=True`) and carry `ask` rules in `config/agents.json`, so
  OpenMinion's ActionPolicy asks the turn's `approval_callback`:
  `allow_once` runs the handler exactly once (one-time grant, the next write asks
  again), `deny` leaves the proposal `denied` and the handler never runs, and no
  operator means deny. `issue-radar proposals` lists proposals and the approval trail.
- **Single-file dashboard.** `docs/index.html`: inline CSS/JS and embedded JSON, no
  CDN, opens offline. Filters by text / category / severity / approval status /
  needs-info / P0-P1; decision evidence, staged proposals, approval trail and the
  hand-written reference comparison. Rendered by `scripts/demo_gate.py`
  (`make demo-gate`) or `issue-radar dashboard`.
- **`openminion` 0.1.27 re-check.** 10 probes and 38 offline tests re-run on
  0.1.27 (2026-12-19): same verdicts as 0.1.26 — three confirmed bugs (P04, P09,
  P10), three rough edges (P05, P07, P08), four passes; results archived under
  `evidence/probes/versions/0.1.27/`.
- Tests: 23 → 38 (approval gate with real `Agent.run` turns for deny / allow-once
  / no-callback, handler checks, dashboard payload/HTML, staging).
- Demo video re-rendered from the same recorded run with the 0.1.27 probe panel and
  the current test count (38).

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
- 2026-12-19: re-verified on openminion 0.1.27 (38 tests, same ten verdicts as 0.1.26);
  approval gate, single-file dashboard and re-rendered demo (see v1.1.0).
