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

## Documentation & SDK Findings
- [SDK Workflow](docs/SDK_WORKFLOW.md)
- [Building Blocks Tested](docs/BUILDING_BLOCKS_TESTED.md)
- [What We Learned](docs/WHAT_WE_LEARNED.md)
- Minimal Repros: `repros/repro_cortensor_env_override.py`, `repros/repro_tool_vs_output_type.py`, `repros/repro_output_type_no_schema.py`

## License
MIT ([LICENSE](LICENSE))
