# Runbook Sentinel — OpenMinion 0.1.26 SDK Workflow

This document explains how `src/runbook_sentinel/` integrates OpenMinion `0.1.26` public primitives with application-owned SQLite tracking and deterministic grounding checks.

## Architecture Boundary

```
  CLI / run_demo.py
         │
         ▼
  AuditStore (SQLite: request_id ─► session_id, run_id, verdict)
         │
         ▼
  RunbookSentinel (owns single shared APIRuntime)
         │
         ├─► 1. Primary Agent (agent_id="default", tools=[READ_ONLY x4])
         │        ├─► inspect_git_history        ─┐
         │        ├─► triage_ci_log               │  Recorded in
         │        ├─► verify_runbook_commands     ├─► EvidenceLedger
         │        └─► probe_openminion_config    ─┘   (SHA-256 + ev-N-hash)
         │
         ├─► 2. Post-Turn Grounding Check (verify_report_grounding)
         │        ├─ Rejects fabricated evidence_ref / SHA / env identifiers
         │        ├─ On fail: 1 correction turn in same session_id
         │        └─ On 2nd fail or echo/toolless model: deterministic fallback
         │
         ├─► 3. Auditor Subagent (subagent(primary, tools=[verify_ledger_claims]))
         │        └─ Independent read-only audit against recorded EvidenceLedger
         │
         ├─► 4. Approval-Gated Writer Agent
         │        ├─ @tool(dangerous=True) write_remediation_report
         │        ├─ action_policy: enforce_safe + rule mode="ask"
         │        └─ Executes ONLY if approval_callback returns True
         │
         ├─► 5. Streaming Follow-Up (APIRuntime.submit_turn -> handle.stream)
         │        └─ Collects TurnChunk kinds (status, final_text) + TurnResponse
         │
         └─► 6. Portable Incident Memory (openminion.modules.memory.portability)
                  └─ export_bundle ─► save_bundle ─► load_bundle ─► import_bundle
```

## Public SDK Entrypoints Used

| Component | Symbol / API | Location in App | Purpose |
| --- | --- | --- | --- |
| Runtime container | `openminion.APIRuntime.from_config_path` | `src/runbook_sentinel/agent.py` | Loads isolated `agents.json`, `home_root`, `data_root`, SQLite storage, and policy engine |
| Declarative agent | `openminion.Agent`, `Agent.run` | `src/runbook_sentinel/agent.py` | Runs triage, correction, and gated report persistence |
| Tool declarations | `openminion.tool` (`min_scope="READ_ONLY"`, `dangerous=True`) | `src/runbook_sentinel/tools.py` | Registers scoped DevOps tools cleanly and temporarily per run |
| Subagent delegation | `openminion.subagent` | `src/runbook_sentinel/agent.py` | Spawns bounded read-only `evidence_verifier` subagent |
| Policy approval | `approval_callback` + `action_policy` | `src/runbook_sentinel/agent.py`, `config_presets.py` | Blocks disk writes (`remediation_report.md`, `triage_summary.json`) unless approved |
| Streaming turn handle | `APIRuntime.submit_turn`, `handle.stream`, `handle.result` | `src/runbook_sentinel/agent.py` | Captures live `TurnChunk` lifecycle status and final reply |
| Portable memory | `MemoryBundle`, `export_bundle`, `save_bundle`, `load_bundle`, `import_bundle` | `src/runbook_sentinel/agent.py` | Persists incident findings as a portable `memory_bundle.v1` JSON artifact |
