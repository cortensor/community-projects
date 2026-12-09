# Release notes

## 0.1.0 — 2026-12-09

First release, built for Cortensor Hackathon #5.

- Three-step OpenMinion workflow (fetch → classify → approval-gated save)
  sharing one session id.
- `fetch_open_issues` read-only tool over the GitHub REST API (PRs filtered).
- Typed `TriageReport` structured output with Pydantic validation.
- Deterministic Markdown rendering, grouped by priority.
- Pollinations pacing proxy (`tools/pollinations_pacer.py`) for free-tier
  provider runs.
- Offline mode (`--issues-file`) and an offline pytest suite (6 tests).
