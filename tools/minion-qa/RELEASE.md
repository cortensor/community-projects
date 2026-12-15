# Release Notes — MinionQA

## v0.1.0 — 2026-12-14

- Initial release of **MinionQA**, an OpenMinion 0.1 Python SDK release-readiness, preflight, and regression verification agent.
- Implemented deterministic inspection primitives and OpenMinion `@tool` bindings (`READ_ONLY` + approval-gated `qa_execute_tests`).
- Implemented both `Agent` (`output_type=QAReport`, streaming, `approval_callback`) and `APIRuntime` (`submit_turn`, `handle.stream`, `resolve_approval`) execution modes.
- Added SQLite `QALedger` for audit history and regression deltas (`+N / -N` score comparison against prior verdict).
- Added CLI subcommands: `minion-qa probe`, `minion-qa audit`, and `minion-qa history`.
- Added unit/SDK tests, Cortensor project metadata (`PROJECTS.yml`, `STATUS.md`, `RELEASE.md`), and OpenMinion 0.1.26 SDK findings report.
