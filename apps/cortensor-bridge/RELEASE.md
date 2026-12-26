# Release History

## v0.3.0 (2026-12-15)

- Upgraded package version to `0.3.0` (`pyproject.toml`, `src/cortensor_bridge/__init__.py`, `plugins/cortensor_bridge/cortensor_bridge.manifest.json`) and bumped pinned dependency to `openminion==0.1.27`.
- Verified `11/11` automated tests (`pytest -v`), `0` ruff lint errors, `cortensor-bridge doctor --json`, and `cortensor-bridge simulate --json` on `openminion==0.1.27` with zero breaking changes.
- Re-ran all 5 upstream reproduction scripts (`repros/repro_1_submit_turn.py` through `repro_5_submit_turn_replay.py`) on `openminion==0.1.27`: confirmed that issues `#1009`-`#1012` and the `build_recipe()` unknown `tool_id` rough edge (`repro_4`) still reproduce on `0.1.27`.
- Re-verified live Cortensor Portal (`https://api.cortensor.app/v1`) on `2026-12-15` and refreshed `examples/live_runs/live_verification_report.json`: `/v1/models` (`940ms`), `/v1/completions` (`16.1s`), `/v1/messages` (`22.3s`), `CortensorProvider(api_mode="openai_chat")` (`17.8s`, `97` tokens), `oss-20b` PoI fidelity (`100%` JSON / `100%` PoI, `21.5s` p50), `gemma4` PoI fidelity (`100%` JSON / `100%` PoI, `21.1s` p50), `qwen` (both runs timed out at `45s`), static `openminion doctor --json` (`22 ok, 0 fail`), while `doctor --check-turn` (`90s` timeout) and full `submit_turn` Brain runs (`180s` `turn_timeout`) remain blocked on Portal `oss-20b`.
- Added GitHub Actions CI workflow (`.github/workflows/ci.yml`) testing Python `3.12` and `3.13` on `ubuntu-latest` (`ruff`, `pytest -v`, `cortensor-bridge doctor --json`, `cortensor-bridge simulate --json`) plus the CI status badge in `README.md`.
- Expanded secret-prefix guards in `examples/run_live_verification.py` and updated `README.md`, `STATUS.md`, `PROJECTS.yml`, `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, and `DORAHACKS_SUBMISSION.md`.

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
