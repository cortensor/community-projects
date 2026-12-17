# Building Blocks Tested (OpenMinion `0.1.27`)

| OpenMinion Building Block | How Tested | Result | Notes & Rough Edges |
|---|---|---|---|
| `OpenMinionConfig.from_dict` | Programmatic config construction (`echo`, `openai`, `cortensor`) | **Pass** | Requires explicit `agents` catalog and `default_agent` when multiple profiles exist. |
| `APIRuntime.from_config` | Isolated `home_root` / `data_root` lifecycle in `tests/test_auditor.py` & `demo/` | **Pass** | Clean startup/teardown via `runtime.close()`, safe on Windows paths. |
| `@openminion.tool(min_scope="READ_ONLY", idempotent=True)` | 3 diagnostic tools (`probe_endpoint`, `inspect_schema_budget`, `check_audit_history`) | **Pass** | Runs without blocking confirmation prompts while keeping default `WRITE_SAFE` gated. |
| `@openminion.tool()` (`WRITE_SAFE`) + `approval_callback` | `write_audit_packet` tool in Turn 4 | **Pass** | Properly pauses/checks `approval_callback` before writing disk artifacts. |
| `Agent(..., output_type=AuditVerdict)` | Separate synthesis turn in same `session_id` | **Pass** | Separating tool turns from `output_type` avoids JSON-in-prose wrapping on OpenAI-compatible routers. |
| `openminion.api.subagent` (`SubagentRunContext`) | Bounded `audit_reviewer` child agent (`timeout_seconds=30`, `output_type=ReviewOpinion`) | **Pass** | Enforces isolated child context without leaking parent hidden reasoning. |
| `CortensorProviderConfig` & `resolve_cortensor_runtime_config` | Repro `repros/repro_cortensor_env_override.py` | **Pass w/ Note** | Valid env overrides (`CORTENSOR_API_URL`, `CORTENSOR_SESSION_ID`, `CORTENSOR_MAX_TOKENS`) apply cleanly; invalid `<= 0` integers silently revert to defaults. |
