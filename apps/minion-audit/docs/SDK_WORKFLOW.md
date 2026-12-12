# OpenMinion 0.1.26 SDK Workflow

`minion-audit` uses the **OpenMinion 0.1.26 Python SDK** as its core execution runtime rather than wrapping raw HTTP calls. Every stage maps directly to a documented SDK building block.

## End-to-End Execution Pipeline

```mermaid
flowchart TD
    A[CLI: minion-audit audit TARGET --config agents.json] --> B[APIRuntime.from_config_path<br/>isolated home/data roots + runtime_posture]
    B --> C[Primary Agent: minion-auditor<br/>forced_tools=scan_repository_findings<br/>output_type=AuditVerdict]
    C -->|run_stream on_delta| D[READ_ONLY @tool calls<br/>scan_repository_findings / inspect_file_excerpt / inspect_agents_config]
    D --> E[Validated AuditVerdict<br/>with multi-JSON recovery guard]
    E -->|optional --verify-subagent| F[Bounded subagent: policy-verifier<br/>read-only cross-check + #949 agent_id guard]
    F -->|optional --follow-up| G[Session continuity turn<br/>same session_id + thread_id / resume=True]
    G -->|optional --report| H[Policy-gated write turn<br/>WRITE_SAFE @tool write_audit_report]
    H --> I{OpenMinion approval_callback}
    I -->|--approve-write| J[ALLOW: Markdown report persisted]
    I -->|default / deny| K[DENY: Write blocked cleanly before tool runs]
    J --> L[Optional MemoryBundle.to_json export]
    K --> L
```

## Why Each OpenMinion Building Block Matters Here

1. **Application-Owned `APIRuntime` (`src/minion_audit/agent_runner.py`)**
   - `APIRuntime.from_config_path(str(cfg), logging_mode="interactive")` boots once and is shared across the primary auditor, optional bounded verifier subagent, session follow-up, and policy-gated writer, then closed in `finally: runtime.close()`.
   - `runtime.runtime_posture(agent_id=...)` and `runtime.tool_inventory_report()` provide inspectable pre-flight diagnostics.
   - Isolated `OPENMINION_HOME` / `OPENMINION_DATA_ROOT` directories prevent tests and CLI runs from polluting a developer's personal `~/.openminion` state.

2. **Risk-Scoped `@tool` Functions (`src/minion_audit/tools.py`)**
   - **Read tools** (`scan_repository_findings`, `inspect_file_excerpt`, `inspect_agents_config`) declare `@tool(min_scope="READ_ONLY", idempotent=True)` so OpenMinion's default action policy runs them without blocking prompts while keeping workspace-boundary enforcement and secret redaction active.
   - **Write tool** (`write_audit_report`) declares `@tool(min_scope="WRITE_SAFE", idempotent=False)` so OpenMinion's policy engine automatically intercepts it and routes confirmation through `approval_callback`.

3. **Deterministic Grounding via `forced_tools` + Structured `output_type`**
   - Setting `forced_tools=["scan_repository_findings"]` guarantees the agent collects real AST/config evidence before reasoning.
   - Setting `output_type=AuditVerdict` enforces Pydantic v2 validation on the final verdict. When provider prose wraps an earlier diagnostic JSON snippet before the final JSON object (an OpenMinion 0.1.26 bug we reproduced and patched in `patches/0002-fix-agent-json-object-recovery.patch`), `extract_schema_valid_json()` recovers the schema-valid object without losing deterministic evidence.

4. **Streaming, Bounded Delegation, Policy Confirmation, and Portable Memory**
   - `Agent.run_stream(on_delta=...)` forwards live turn progress events to the terminal.
   - `subagent(auditor, name="policy-verifier", ...)` isolates verification context with a bounded timeout and explicit read-only tool allowlist (with a one-line workaround for upstream issue `#949`, where `subagent()` omits `parent.agent_id`).
   - `approval_callback(tool_name, args, approval_id)` gives the operator deterministic allow/deny control over `write_audit_report`.
   - `MemoryBundle(items=..., metadata=...).to_json()` exports findings into OpenMinion's portable memory snapshot format.
