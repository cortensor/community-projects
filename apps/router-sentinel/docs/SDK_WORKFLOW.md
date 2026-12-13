# OpenMinion `0.1.26` SDK Workflow — `router-sentinel`

This document explains how **`router-sentinel`** uses the official **OpenMinion `0.1.26` Python SDK** as its core runtime — not as a thin wrapper.

## End-to-End Runtime Flow

```text
CLI (`router-sentinel audit` / `doctor`)
   │
   ▼
build_openminion_config(mode="cortensor" | "pollinations" | "openai" | "openrouter" | "ollama" | "echo")
   │  Constructs post-CSC OpenMinionConfig with `coordinator` & `mcp_specialist` AgentProfileConfigs
   ▼
APIRuntime.from_config(config=cfg, home_root=..., data_root=...)
   │  Boots SQLite SessionStore, Memory migrations (v1..v10), ToolRegistry, ActionPolicy, Telemetry
   ▼
Agent(name="router-sentinel-coordinator", runtime=rt, tools=[...], handoffs=[Handoff(subagent)])
   │
   ├──► Turn 1: agent.run(prompt, approval_callback=policy_gate)
   │       ├─► @tool(min_scope="READ_ONLY")  → probe_http_endpoint / probe_mcp_server / probe_cortensor_router / audit_endpoint
   │       │     (Auto-approved by OpenMinion ActionPolicy; fetches live HTTP/402/MCP/Router telemetry)
   │       ├─► @tool(min_scope="WRITE_SAFE") → write_incident_brief
   │       │     (Routed through approval_callback; writes Markdown runbook only when permitted)
   │       ├─► @tool(min_scope="POWER_USER", dangerous=True) → quarantine_endpoint
   │       │     (Blocked by default approval_callback; prevents accidental endpoint blacklisting)
   │       └─► Handoff → bounded subagent(parent, timeout_seconds=45)
   │
   └──► Turn 2 (Full Mode): agent.run(followup, session_id=t1.session_id, resume=True)
           Resumes the durable SQLite thread to produce P0/P1/P2 Cortensor hardening checklist
   │
   ▼
Diagnostics & Artifacts
   ├─► latest_audit_brief.md      (Operator-readable Markdown audit brief)
   ├─► latest_run_trace.json      (Machine-readable run IDs, stats, approvals, SQLite & MemoryBundle summary)
   └─► runtime.close()            (Clean lifecycle shutdown)
```

## Provider Switching (Zero Code Changes)
- **Cortensor Router / Portal (First-Class):** Set `CORTENSOR_BASE_URL` and `CORTENSOR_API_KEY` (optional `CORTENSOR_MODEL=gpt-oss-20b`), then run `router-sentinel audit --provider cortensor`.
- **Zero-Key Out-of-the-Box Real LLM:** Run `router-sentinel audit --provider pollinations --no-followup` — uses the compact 1-tool profile (`audit_endpoint`) to stay under 16K chars while making real OpenAI-compatible LLM tool calls at `$0` cost.
- **OpenAI / OpenRouter / Local Ollama / Deterministic Echo:** Pass `--provider openai|openrouter|ollama|echo`.
