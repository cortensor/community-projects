# Status: cortensor-bridge

- **Version:** `v0.3.0`
- **Status:** Active (Prepared for Cortensor Hackathon #5; MIT License)
- **Repository:** https://github.com/Terrakin99/cortensor-bridge (CI added in `.github/workflows/ci.yml` for Python 3.12 and 3.13)
- **DoraHacks Submission:** https://dorahacks.io/build/53481 | **Community PR:** `#139` (`cortensor/community-projects`)
- **Demo Video (`v0.2.0` Release Asset):** https://github.com/Terrakin99/cortensor-bridge/releases/download/v0.2.0/cortensor_bridge_demo.mp4
- **OpenMinion SDK:** Pinned `openminion==0.1.27` (verified on Python `3.15.2`, Windows on `2026-12-15`)
- **Automated Tests:** `11 / 11` passing (`pytest -v`), `0` ruff errors (`ruff check src plugins tests examples demo`), `cortensor-bridge doctor --json` and `cortensor-bridge simulate --json` both exit `0`
- **Live Verification:** Re-verified on `2026-12-15` against live Cortensor Portal (`https://api.cortensor.app/v1`: `oss-20b`, `gemma4`, `qwen`, `/v1/models`, `/v1/completions`, `/v1/messages`, `CortensorProvider`, and `openminion==0.1.27` runtime), plus earlier multi-provider runs on Gemini `gemini-3.1-flash-lite-preview`, Gemma 4 `gemma-4-26b-a4b-it`, and Groq `qwen/qwen3.8-27b` (`examples/live_runs/live_verification_report.json`)
- **Upstream OpenMinion Issues (`#1009`-`#1012`):** `4/4` independently confirmed by `@wireindevice` on `dev` (`e2689d8e`, `#1012` high-priority, core hold active). All four issues plus `repro_4` (`build_recipe()` unknown `tool_id`) still reproduce on PyPI `openminion==0.1.27` (`2026-12-15`). Fix PRs `#1013`, `#1014`, and `#1015` remain in Draft pending contract sign-off.

## Known Issues & Limitations

- Live Cortensor Portal (`https://api.cortensor.app/v1`) handles direct OpenAI-chat JSON/PoI checks (`oss-20b` at `21.5s` p50 and `gemma4` at `21.1s` p50, both `100%` valid JSON and `100%` PoI agreement) and `CortensorProvider(api_mode="openai_chat")` (`17.8s`), while `qwen` timed out at `45s` on both runs. Full OpenMinion `0.1.27` Brain turns (`doctor --check-turn` at `90s` and `submit_turn` cutover runs at `180s`) still hit `subprocess_timeout` / `turn_timeout` on Portal `oss-20b` (consistent with the `0.1.25` Portal `HTTP 502` / latency bottleneck).
- Direct Cortensor Router (`/api/v2/completions`) fault paths (`urn:blob`, `session_ids` failover, benign `"message"` envelope) continue to be verified locally via `CortensorFaultSimulator`.
- Due to OpenMinion `#870`/`#895` (`task_context` preflight collisions across distinct tool turns on a reused `session_id`), each approval-gated cutover run should use a fresh `session_id` linked via `CutoverLedger`.
