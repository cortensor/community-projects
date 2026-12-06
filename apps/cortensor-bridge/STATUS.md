# Status: cortensor-bridge

- **Version:** `v0.1.0`
- **Status:** Active (Published for Cortensor Hackathon #5; MIT License)
- **Repository:** https://github.com/Terrakin99/cortensor-bridge
- **Demo Video (`v0.1.0` Release Asset):** https://github.com/Terrakin99/cortensor-bridge/releases/download/v0.1.0/cortensor_bridge_demo.mp4
- **OpenMinion SDK:** Pinned `openminion==0.1.25` (verified on Python `3.15.2`, Windows)
- **Automated Tests:** `10 / 10` passing (`pytest -v`), `0` ruff errors (`ruff check src plugins tests examples demo`)
- **Live Verification:** Verified against Gemini `gemini-3.1-flash-lite-preview`, Gemma 4 `gemma-4-26b-a4b-it`, and Groq `qwen/qwen3.8-27b` (`examples/live_runs/live_verification_report.json`)
- **Upstream OpenMinion Issues Filed:** `#1009`, `#1010`, `#1011`, `#1012` (awaiting maintainer confirmation for Bonus Track fix PRs)

## Known Issues & Limitations

- Cortensor Portal (`api.cortensor.app`) was not directly reachable without a Portal key, so Cortensor Router and Portal fault paths are verified via `CortensorFaultSimulator` alongside live Google AI Studio (Gemini + Gemma 4) and Groq runs.
- Due to OpenMinion `#870`/`#895` (`task_context` preflight collisions across distinct tool turns on a reused `session_id`), each approval-gated cutover run should use a fresh `session_id` linked via `CutoverLedger`.
