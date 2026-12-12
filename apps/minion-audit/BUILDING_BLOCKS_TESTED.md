# Building Blocks Tested (`openminion==0.1.26`)

Environment tested:
- **SDK version:** `openminion==0.1.26` (PyPI wheel + source reference `github.com/openminion/openminion` commit `737d479`)
- **Python:** `3.12.13` (isolated `uv` virtual environment)
- **OS:** Windows 11 (x64)

## Summary Matrix

| Building Block | SDK Surface Tested | Status | Where Exercised | Notes / Edge Cases Found |
| --- | --- | --- | --- | --- |
| **Runtime Lifecycle & Diagnostics** | `APIRuntime.from_config_path`, `runtime_posture()`, `tool_inventory_report()`, `close()` | Worked | `agent_runner.py`, `probe.py`, `test_sdk_integration.py` | Clean shared lifecycle. Unconditionally loads 106 built-in tools on boot; `logging_mode="interactive"` suppresses 46 startup INFO lines. |
| **Agent Execution & Streaming** | `Agent`, `Agent.run()`, `Agent.run_stream(on_delta=...)` | Worked | `agent_runner.py`, live runs | Real model-backed tool execution, token/call metadata (`tool_execution_count`, `tool_verified`, `tool_results`), and delta streaming work reliably. |
| **Native Callable Tools & Risk Metadata** | `@tool(min_scope="READ_ONLY", idempotent=True)` & `@tool(min_scope="WRITE_SAFE", idempotent=False)` | Worked (1 caveat) | `tools.py`, `probe.py` | Read vs. write policy classification works as documented. Confirmed upstream `#1105`: typo in `min_scope` is accepted silently without raising `ValueError`. |
| **Forced Tool Execution** | `Agent(..., forced_tools=[...])` | Worked (1 caveat) | `agent_runner.py`, live runs | Reliably enforces `scan_repository_findings` and `write_audit_report` as first tool calls. Confirmed upstream `#1104`: unknown tool names in `forced_tools` are silently ignored. |
| **Permissions & Human Approval Gate** | `action_policy.mode="auto"` + `approval_callback(tool_name, args, approval_id)` | Worked | `agent_runner.py`, live ALLOW & DENY runs | Both `ALLOW` (writes file) and `DENY` (blocks write before handler runs) work cleanly on `WRITE_SAFE` tools. |
| **Structured Output Coercion** | `Agent(..., output_type=AuditVerdict)` + `AgentOutputValidationError` | Rough Edge (**Bug #2**) | `agent_runner.py`, `test_sdk_findings.py` | `_extract_json_object()` only returns the **first** `{...}` span in prose; if the model cites a diagnostic JSON snippet before the schema-valid JSON verdict, `_coerce_output()` raises `AgentOutputValidationError`. Patch included in `patches/0002-fix-agent-json-object-recovery.patch`. |
| **Peer Handoffs** | `Handoff(target=...)`, `resolved_name()`, `resolved_description()` | Rough Edge (**Bug #1A & #1B**) | `probe.py`, `test_sdk_findings.py` | Whitespace-only `target.instructions` (`"   \n  "`) crashes `resolved_description()` with `IndexError: list index out of range`. Whitespace-only `Handoff.name` / `description` returns `""` instead of falling back. Patch included in `patches/0001-fix-handoff-whitespace-resolution.patch`. |
| **Bounded Subagents** | `subagent(parent, name=..., tools=..., timeout_seconds=...)` | Worked (1 caveat) | `agent_runner.py`, `probe.py` | Isolated child context & timeout enforcement work well. Confirmed upstream `#949`: `subagent()` omits `parent.agent_id`, routing child turns to the default profile unless caller copies `child.agent_id = parent.agent_id`. |
| **Sessions & Multi-Turn Resume** | `session_id`, `thread_id`, `resume=True` | Worked | `agent_runner.py`, live runs | Persists session state in isolated SQLite storage and supports follow-up turns on the same session/thread. |
| **Portable Memory** | `MemoryBundle(items=..., metadata=...)`, `to_json()`, `from_json()` | Worked | `agent_runner.py`, `test_sdk_integration.py` | Deterministic JSON serialization/deserialization for exporting structured audit findings. |
| **Providers & Config Alignment** | `openminion setup`, `openrouter`, `openai` (Gemini / Cortensor Portal), `cortensor` (`CortensorProvider`), `echo` | Rough Edge (**Bug #3 + DX-01**) | `configs.py`, `probe.py`, `test_sdk_findings.py` | 1) Setup preset IDs (`cortensor-portal`, `gemini`) are rejected if placed in `agents.<id>.provider` (`DX-01`). 2) `CortensorProvider.complete()` raises raw `AssertionError` when `empty_result_max_attempts <= 0` (patch in `patches/0003-fix-cortensor-empty-attempts-guard.patch`). 3) `openminion setup` writes an absolute machine path into `storage.path`. |

## Reproducible Verification Command

Run our offline compatibility & bug-reproduction harness at any time (no API key required):

```bash
minion-audit probe
pytest -v
```
