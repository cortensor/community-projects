# Release Notes – MinionTest

## Unreleased – 2026-12-08
- Offline replay demo: `--record DIR` / `--replay DIR`, with a recorded run in `demo/pricing/` (no key, no network)
- Import guard: a fix cannot add an import that does not resolve; benchmark keeps each run's first test draft
- CI (offline unit tests on Ubuntu and Windows, pinned actions) and Dependabot
- Benchmark v7: success 16/20, seeded bug found 19/20, 3 false positives, 0 errors

## v0.1.0 – 2026-12-07
- Initial release for Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK)
- Staged agent pipeline with code-verified steps and human approval for writes
- Code-enforced guards: spec-only writing, documented-example guard, quote-grounded verdicts
- Oracle benchmark, 12 SDK findings, product feedback (`WHAT_WE_LEARNED.md`)
- Upstream issues: openminion/openminion #1019, #1020, #1021, #1022; data added to #719
