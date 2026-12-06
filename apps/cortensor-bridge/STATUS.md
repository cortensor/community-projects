# Status: cortensor-bridge

- **Version:** `v0.2.0`
- **Status:** Active (Published for Cortensor Hackathon #5; MIT License)
- **Repository:** https://github.com/Terrakin99/cortensor-bridge
- **Demo Video (`v0.2.0` Release Asset):** https://github.com/Terrakin99/cortensor-bridge/releases/download/v0.2.0/cortensor_bridge_demo.mp4
- **OpenMinion SDK:** Pinned `openminion==0.1.25` (verified on Python `3.15.2`, Windows)
- **Automated Tests:** `11 / 11` passing (`pytest -v`), `0` ruff errors (`ruff check src plugins tests examples demo`)
- **Live Verification:** Verified against live Cortensor Portal (`https://api.cortensor.app/v1`: `oss-20b`, `gemma4`, `qwen`, `/v1/models`, `/v1/completions`, `/v1/messages`, `CortensorProvider`, and `openminion` runtime) plus Gemini `gemini-3.1-flash-lite-preview`, Gemma 4 `gemma-4-26b-a4b-it`, and Groq `qwen/qwen3.8-27b` (`examples/live_runs/live_verification_report.json`)
- **Upstream OpenMinion Issues (`#1009`-`#1012`):** `4/4` independently confirmed by `@wireindevice` on `dev` (`e2689d8e`, `#1012` high-priority, core hold active, follow-up >= `2026-12-13 UTC`). Fix PRs `#1013`, `#1014`, and `#1015` remain in Draft pending contract sign-off.

## Known Issues & Limitations

- Live Cortensor Portal (`https://api.cortensor.app/v1`) handles direct OpenAI-chat JSON/PoI checks (`oss-20b` and `gemma4` both `100%` valid JSON and `100%` PoI agreement) and compact native tool calls (`16.1-25.8s` on `oss-20b`), while OpenMinion `0.1.25` Brain turns (`5,466`-char `submit_output` entry call) hit Portal `HTTP 502: Model tool arguments do not match the advertised schema.` (`53.4-77.1s`) or `turn_timeout` at `180s`.
- Direct Cortensor Router (`/api/v2/completions`) fault paths (`urn:blob`, `session_ids` failover, benign `"message"` envelope) continue to be verified locally via `CortensorFaultSimulator`.
- Due to OpenMinion `#870`/`#895` (`task_context` preflight collisions across distinct tool turns on a reused `session_id`), each approval-gated cutover run should use a fresh `session_id` linked via `CutoverLedger`.
