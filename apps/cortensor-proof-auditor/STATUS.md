# Project Status — `cortensor-proof-auditor`

- **Version:** `0.1.0`
- **Track:** Cortensor Hackathon #5 (OpenMinion 0.1)
- **OpenMinion SDK:** `openminion==0.1.27`
- **Status:** Working MVP (`pytest` verified + live local Ollama model run verified)
- **Last Updated:** `2026-12-16`

## Completed

- [x] Deterministic security, permission-boundary, and Cortensor endpoint scanner (`PA-SEC-001..003`, `PA-PERM-001..002`, `PA-CORT-001`) with automatic secret redaction
- [x] OpenMinion `0.1.27` `@tool` integration separating read-only tools (`dangerous=False, idempotent=True`) from write tools (`dangerous=True`)
- [x] Isolated `APIRuntime.from_config(...)` + `AgentProfileConfig` + `Agent` orchestration with `forced_tools`, `action_policy`, `approval_callback`, and durable `SessionStore`
- [x] Runtime building-block probe CLI (`probe`), deterministic offline CLI (`scan`), and live model-backed CLI (`run`)
- [x] Automated test suite (`pytest -v`) passing on Python 3.12 / Windows
- [x] Live model-backed verification via local `ollama` (`qwen2.5:1.5b`)
- [x] `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md`

## Next Milestones

- [ ] Demo video recording (`1–3 min`) demonstrating `scan`, `probe`, and live `run`
- [ ] Optional multi-agent `subagent` / `Handoff` remediation verifier mode
- [ ] Upstream PR to `cortensor/community-projects` + DoraHacks Build submission
