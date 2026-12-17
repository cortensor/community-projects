# OpenMinion 0.1 SDK Workflow

`cortensor-router-auditor` exercises the canonical OpenMinion 0.1 Python API surface:

```text
APIRuntime.from_config(OpenMinionConfig)
  │
  ├─► Turn 1: Agent(name="gatherer", tools=[probe_endpoint, inspect_schema_budget, check_audit_history])
  │     • All 3 tools decorated with @tool(min_scope="READ_ONLY", idempotent=True)
  │     • Executes deterministic HTTP endpoint checks + 4K/8K schema token audit + SQLite ledger lookup
  │
  ├─► Turn 2: Agent(name="verdict_synth", output_type=AuditVerdict, session_id=...)
  │     • Separated from tool-calling turn to guarantee clean Pydantic validation across providers
  │
  ├─► Turn 3: subagent(coordinator, name="audit_reviewer", output_type=ReviewOpinion, timeout_seconds=30)
  │     • Bounded child context (SubagentRunContext: no parent transcript inheritance, typed handback)
  │
  └─► Turn 4 (Approval-Gated): Agent(name="packet_writer", tools=[write_audit_packet])
        • Default WRITE_SAFE policy triggers approval_callback before persisting markdown packet
```

## Supported Providers
1. **`cortensor`**: Uses `CortensorProvider` (`/api/v2/completions` + `CORTENSOR_SESSION_ID` / `CORTENSOR_API_URL` env overrides).
2. **`openai`**: Targets any OpenAI-compatible gateway (`OPENAI_BASE_URL` / `DEEPSEEK_BASE_URL`, `OPENAI_API_KEY` / `DEEPSEEK_API_KEY`).
3. **`echo`**: Zero-key deterministic baseline for offline tests and CI.
