# Release Notes — Minion Sentinel

## v0.1.0 — 2026-12-11
- Initial release for **Cortensor Hackathon #5**.
- Implemented `minion-sentinel scan-local` (deterministic tree, git diff, redacted secret scan, OpenMinion 0.1 public API import check, `pytest` smoke runner).
- Implemented `minion-sentinel audit` backed by OpenMinion `Agent`, `subagent` verifier, `APIRuntime.submit_turn()` streaming, `MemoryBundle` recall/persistence, and `ActionPolicy`-gated `write_audit_report`.
- Added `.agents/skills/cortensor-audit/SKILL.md`, `fixtures/sample_hackathon_repo`, `BUILDING_BLOCKS_TESTED.md`, and `WHAT_WE_LEARNED.md` documenting live findings and upstream issues (`openminion#1087`, `openminion#1088`).
