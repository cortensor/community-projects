# Release Notes — `router-sentinel`

## v0.1.0 (2026-12-13)
- Initial Cortensor Hackathon #5 release targeting `openminion==0.1.26` (Python 3.11+).
- Implemented 6 `@tool`-decorated endpoint audit & governance tools spanning `READ_ONLY`, `WRITE_SAFE`, and `POWER_USER` (`dangerous=True`) scopes.
- Added post-CSC `OpenMinionConfig` builder supporting `cortensor`, zero-key `pollinations`, `openai`, `openrouter`, `ollama`, and `echo`.
- Wired `Handoff` + bounded `subagent`, `approval_callback` safety gate, durable SQLite session resumption (`resume=True`), `MemoryBundle` persistence verification, and `router-sentinel doctor` runtime diagnostics.
- Added 11 automated tests (`test_tools.py`, `test_sdk_integration.py`, `test_sdk_findings.py`), detailed `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `docs/SDK_WORKFLOW.md`, and proposed SDK patch `patches/0001-validate-tool-min-scope.patch`.
