# Release Notes

## v0.1.0 (2026-12-17)
- Initial release for **Cortensor Hackathon #5**.
- Implemented `fetch_github_issue` under `@tool(min_scope="READ_ONLY", idempotent=True)` to inspect live GitHub issues and count `/attempt`, `/claim`, and PR/bot competition signals.
- Integrated `OpenMinionConfig.from_dict`, `APIRuntime.from_config`, `runtime.run_turn`, and Pydantic `TriageReport` validation with explicit `verdict_source` (`LLM (Parsed JSON)` vs `RULE_FALLBACK`) transparency.
- Added local Web Dashboard (`web.py`), automated 1080p narrated demo recorder (`record_demo.py`), standalone SDK bug reproduction (`repro_sdk_finding.py`), and upstream patch (`patches/0001-fix-legacy-provider-error-message.patch`).
