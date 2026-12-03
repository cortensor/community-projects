# Release History — CortensorSentinel

## v1.0.0 — 2026-12-03

- Initial release for **Cortensor Hackathon #5** built on `openminion==0.1.25`.
- Added `SentinelOrchestrator` combining `APIRuntime`, `Agent`, `@tool`, `subagent()`, `approval_callback`, persistent SHA-256 sessions, and `build_tool_inventory_report` diagnostics.
- Added 6-probe OpenMinion `0.1.25` verification harness (`probes/run_probes.py`) reproducing and documenting upstream shared-runtime `@tool` collision (`openminion/openminion#973`) and linking upstream fix PR (`openminion/openminion#974`).
- Added FastAPI backend (`cortensor_sentinel.server`), zero-install interactive web dashboard (`web/index.html`), and 5/5 passing pytest unit & SDK integration tests.
