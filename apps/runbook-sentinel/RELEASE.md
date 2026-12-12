# Release History

## v0.1.0 · 2026-12-12

- Initial release of **Runbook Sentinel** for **Cortensor Hackathon #5** targeting `openminion==0.1.26`.
- Added 4 path-confined read-only DevOps inspection `@tool`s (`inspect_git_history`, `triage_ci_log`, `verify_runbook_commands`, `probe_openminion_config`) with inline credential-span redaction and idempotent SHA-256 `EvidenceLedger` indexing.
- Added OpenMinion `Agent`, verifier `subagent`, `@tool(dangerous=True)` + `action_policy` operator approval gate (`write_remediation_report`), single-turn ungrounded-draft correction loop, `APIRuntime.submit_turn` streaming follow-up, and `MemoryBundle` export/import round-trip.
- Added SQLite `AuditStore` mapping application `request_id`s to OpenMinion `session_id` / `run_id` / `result_id` with conflict rejection.
- Added `config_presets.py` presets for `cortensor-portal`, `cortensor-router`, `gemini`, `openai`, `openrouter`, `groq`, `ollama`, and `echo`.
- Added 1-command `run_demo.py`, CLI (`runbook-sentinel`), and offline `pytest` suite (`21` offline tests + `1` opt-in `@pytest.mark.live` test).
