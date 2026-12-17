# Release history

## v0.1.0 — 2026-12-17

First public release, built for Cortex Hackathon #5 (Cortensor / OpenMinion 0.1 SDK).

- `python -m reprominion reproduce <issue>` — fetch issue → structured ReproPlan → sandboxed
  reproduction on a pinned package version → deterministic verdict
  (`REPRODUCED` / `NOT_REPRODUCED` / `INCONCLUSIVE`) → `repro.py`, `REPORT.md`, `verdict.json`.
- `python -m reprominion publish <issue>` — approval-gated comment draft (never auto-posts).
- OpenMinion SDK blocks: Agent + tools/scopes + forced tools, structured output, sessions,
  memory, skills, bounded verifier subagent, approval callback, streaming progress, provider
  fallback (ProviderError/timeout), `doctor` diagnostics surface.
- Evidence: `demo/RUN_MANIFEST.json`, `demo/1219/*` (real-model REPRODUCED, deterministic).
- Filed findings: #1242, #1243, #1244; fix PRs #1251, #1250, #1249.
