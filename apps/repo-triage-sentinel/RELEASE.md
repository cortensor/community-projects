# Release Notes — RepoTriageSentinel

## v2.0.0 (0.1.27 Verification Update) — 2026-12-17
- Upgraded runtime compatibility and automated test suite to PyPI **`openminion==0.1.27`** (`12/12` passing tests).
- Updated regression tests to confirm all 3 merged upstream PRs (`#862`, `#863`, `#864`) shipped in `v0.1.25–0.1.27`.
- Added native `gemini` OpenAI-compatible provider preset (`GEMINI_API_KEY`) and archived a sanitized live `gemini-2.5-flash` audit run (`20` HTTP 200 calls, `56` stream events, `27s`) in `examples/live_run_0_1_27/`.
- Documented 3 newly observed `0.1.27` runtime findings (`ClosureJudgment.final_answer` JSON double-decoding, `event_writes.py:29` depth-6 Handoff truncation, and `Agent._build_payload` missing schema injection) in `SDK_FEEDBACK_REPORT.md`.
- Updated GitHub Pages showcase and prepared `cortensor/community-projects` submission under `apps/repo-triage-sentinel/`.

## v2.0.0 — 2026-11-25
- Added isolated peer `Handoff` (`transfer_to_security_specialist`), bounded `subagent()` (`release_brief_writer`), `run_stream(on_delta=...)`, and cross-run `MemoryBundle` regression diffing.
- Hardened `write_triage_report` with host-scoped `scoped_write_root()` path-traversal and `.git/` write protection.
- Authored 5 verified patches and submitted upstream PRs `#862`, `#863`, and `#864` to `OpenMinion/openminion` (subsequently merged `2026-11-28` to `2026-11-30`).
- Published minimal-white GitHub Pages showcase and 78s HD demo walkthrough (`v2.0.0` release asset).

## v1.0.0 — 2026-11-23
- Initial OpenMinion 0.1.24 release-readiness and secret-leak triage agent with least-privilege `@tool` separation and offline deterministic OpenAI-compatible test server.
