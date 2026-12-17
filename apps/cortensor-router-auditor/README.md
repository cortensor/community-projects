# Cortensor Router Auditor

A local-first **Cortensor router & OpenMinion tool-schema readiness auditor**, built on the **OpenMinion 0.1 Python SDK** (`openminion==0.1.27`) for **Cortensor Hackathon #5**.

**Demo Video (MP4, 1080p narrated):** [`docs/demo/cortensor-router-auditor-demo.mp4`](docs/demo/cortensor-router-auditor-demo.mp4)

## What It Solves
Builders connecting OpenMinion agents to decentralized Cortensor routers or OpenAI-compatible inference gateways commonly run into three avoidable failures:
1. Unreachable/misconfigured router endpoints (`/api/v2/completions`, `/v1/models`, proxy/TLS mismatches).
2. Tool schema payload bloat (duplicate nested `$defs` / `TaskCondition` definitions overflowing 4K/8K router context windows).
3. Client-side `output_type` validation errors when models wrap JSON or invent mismatched keys.

`cortensor-router-auditor` catches these before runtime using an inspectable 4-turn OpenMinion pipeline:
1. **`gatherer` Agent (`@tool(min_scope="READ_ONLY", idempotent=True)`)**: Calls `probe_endpoint`, `inspect_schema_budget`, and `check_audit_history` (SQLite ledger).
2. **`verdict_synth` Agent (`output_type=AuditVerdict`)**: Synthesizes a typed Pydantic readiness verdict in a separated turn with explicit JSON Schema injection.
3. **`audit_reviewer` Subagent (`openminion.api.subagent`)**: Bounded child agent (`SubagentRunContext`, 30s timeout, isolated context) verifies that the verdict agrees with measured receipts.
4. **`packet_writer` Agent (`@tool()` `WRITE_SAFE`)**: Writes the final Markdown audit packet only when `approval_callback` approves.

## Quickstart (Zero-Key Echo Mode)
```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m pytest tests -q
.venv/Scripts/python.exe demo/run_demo.py
```

## Live Provider / Cortensor Router Mode
```bash
# Cortensor Router mode
CORTENSOR_API_URL=http://127.0.0.1:8080/api/v2/completions \
CORTENSOR_SESSION_ID=1 \
CORTENSOR_API_KEY=... \
python -m cortensor_router_auditor --provider cortensor --approve --out-packet examples/live_audit_packet.md

# OpenAI-compatible live model mode (captured in examples/live_run_receipt.json)
OPENAI_BASE_URL=https://api.deepseek.com/v1 \
OPENAI_API_KEY=... \
python demo/run_live_provider_demo.py
```

## Building Blocks Tested (`openminion==0.1.27`)
Full table in [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md):
- `OpenMinionConfig.from_dict` (**Pass**): Programmatic `echo` / `openai` / `cortensor` config construction (requires explicit `agents` catalog + `default_agent` when multiple profiles exist).
- `APIRuntime.from_config` (**Pass**): Isolated `home_root` / `data_root` lifecycle and clean `runtime.close()`.
- `@openminion.tool(min_scope="READ_ONLY", idempotent=True)` (**Pass**): `probe_endpoint`, `inspect_schema_budget`, `check_audit_history` execute without blocking confirmation prompts.
- `@openminion.tool()` (`WRITE_SAFE`) + `approval_callback` (**Pass**): `write_audit_packet` gates disk writes behind explicit approval.
- `Agent(..., output_type=AuditVerdict)` (**Pass**): Separate synthesis turn in the same `session_id` avoids prose-wrapped JSON failures.
- `openminion.api.subagent` (`SubagentRunContext`) (**Pass**): Bounded `audit_reviewer` child agent (`timeout_seconds=30`, `output_type=ReviewOpinion`) verifies receipt grounding in an isolated context.
- `CortensorProviderConfig` & `resolve_cortensor_runtime_config` (**Pass w/ Note**): Valid `CORTENSOR_*` env overrides apply cleanly; invalid `<= 0` integers revert silently.

## What We Learned
Full notes in [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md) and runnable scripts in `repros/`:
1. **Silent fallback on invalid `CORTENSOR_*` env overrides** (`repros/repro_cortensor_env_override.py`): `_positive_int_override()` silently reverts `CORTENSOR_SESSION_ID="0"` or `CORTENSOR_MAX_TOKENS="-5"` to defaults without logging a warning.
2. **Split `@tool` gathering from `output_type` turns** (`repros/repro_tool_vs_output_type.py`): Combining `@tool` calls and `output_type=BaseModel` in one turn increases prose-wrapped JSON errors on OpenAI-compatible and router models.
3. **`Agent(output_type=...)` does not inject JSON Schema automatically** (`repros/repro_output_type_no_schema.py`): `Agent._build_payload()` in `0.1.27` validates client-side without serializing `model_json_schema()` or `response_format`, so explicit schema injection in `verdict_synth` prevents `AgentOutputValidationError`.
4. **Pre-flight `$defs` budget checking for 4K/8K routers**: Shared nested Pydantic sub-models duplicate `$defs` blocks across `@tool` payloads; `audit_tool_schema_budget()` detects duplicate blocks before live turns.

## Documentation & SDK Findings
- [SDK Workflow](docs/SDK_WORKFLOW.md)
- [Building Blocks Tested](docs/BUILDING_BLOCKS_TESTED.md)
- [What We Learned](docs/WHAT_WE_LEARNED.md)
- Minimal Repros: `repros/repro_cortensor_env_override.py`, `repros/repro_tool_vs_output_type.py`, `repros/repro_output_type_no_schema.py`

## License
MIT ([LICENSE](LICENSE))
