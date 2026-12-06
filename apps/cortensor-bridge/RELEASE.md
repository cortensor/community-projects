# Release History

## v0.2.0 (2026-12-06)

- Ran live verification against Cortensor Portal (`https://api.cortensor.app/v1`) across `/v1/models`, `/v1/chat/completions` (`oss-20b`, `gemma4`, `qwen`), `/v1/completions`, `/v1/messages`, `CortensorProvider(api_mode="openai_chat")`, `openminion doctor --check-turn --json`, and `APIRuntime.submit_turn()`.
- Hardened `plugins/cortensor_bridge/cortensor_bridge.py`: added `"ctp_"` to `_SECRET_PREFIXES`, raised `probe_endpoint` health-probe `max_tokens` from `64` to `256` to avoid reasoning-budget truncation on `oss-20b`, and added envelope findings `nested_gateway_data_choices_envelope` and `reasoning_budget_exhausted_empty_content`.
- Added `--portal-only` support to `examples/run_live_verification.py` and recorded full live Cortensor Portal probes and OpenMinion runtime diagnostics in `examples/live_runs/live_verification_report.json`.
- Updated `README.md`, `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `STATUS.md`, and `demo/cortensor_bridge_demo.mp4` (`11/11` pytest tests passing, `0` ruff errors).
- Updated upstream status: OpenMinion issues `#1009`-`#1012` are `4/4` confirmed by `@wireindevice` on `dev` (`e2689d8e`), with Draft fix PRs `#1013`, `#1014`, and `#1015` held under the active core hold.

## v0.1.0 (2026-12-06)

- Initial public release for Cortensor Hackathon #5 (`openminion==0.1.25`).
- Added reusable `openminion.tools` local manifest plugin `cortensor_bridge` (`probe_endpoint`, `check_tool_fidelity`, `audit_posture`, `write_cutover_profile`) with `ToolDependencyDecl` and secret-hygiene checks.
- Added `APIRuntime.submit_turn()` streamed cutover workbench (`RuntimeTurnHandle` chunk recording, `resolve_approval`, `cancel`, `idempotency_key` enforcement), SQLite `CutoverLedger`, `Handoff`/`subagent()` delegation, and `MemoryBundle` export.
- Added deterministic `CortensorFaultSimulator` covering 6 Portal and Router scenarios.
- Added validated `skills/cortensor-cutover-runbook/SKILL.md` and `cortensor-bridge` CLI (`doctor`, `probe`, `audit`, `cutover`, `delegate`, `simulate`).
- Verified `10/10` unit tests, `ruff check`, live multi-provider verification (`live_verification_report.json`), 1080p demo recording (`demo/cortensor_bridge_demo.mp4`), and filed 4 upstream OpenMinion issues (`#1009`, `#1010`, `#1011`, `#1012`).
