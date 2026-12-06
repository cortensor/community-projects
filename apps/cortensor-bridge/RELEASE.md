# Release History

## v0.1.0 (2026-12-06)

- Initial public release for Cortensor Hackathon #5 (`openminion==0.1.25`).
- Added reusable `openminion.tools` local manifest plugin `cortensor_bridge` (`probe_endpoint`, `check_tool_fidelity`, `audit_posture`, `write_cutover_profile`) with `ToolDependencyDecl` and secret-hygiene checks.
- Added `APIRuntime.submit_turn()` streamed cutover workbench (`RuntimeTurnHandle` chunk recording, `resolve_approval`, `cancel`, `idempotency_key` enforcement), SQLite `CutoverLedger`, `Handoff`/`subagent()` delegation, and `MemoryBundle` export.
- Added deterministic `CortensorFaultSimulator` covering 6 Portal and Router scenarios.
- Added validated `skills/cortensor-cutover-runbook/SKILL.md` and `cortensor-bridge` CLI (`doctor`, `probe`, `audit`, `cutover`, `delegate`, `simulate`).
- Verified `10/10` unit tests, `ruff check`, live multi-provider verification (`live_verification_report.json`), 1080p demo recording (`demo/cortensor_bridge_demo.mp4`), and filed 4 upstream OpenMinion issues (`#1009`, `#1010`, `#1011`, `#1012`).
