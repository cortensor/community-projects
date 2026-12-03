# OpenMinion `0.1.25` Building Blocks Tested

`CortensorSentinel` exercises ten core surfaces of the `openminion==0.1.25` Python SDK across both deterministic probes (`probes/run_probes.py`) and live model-backed execution (`demo.py` via `APIRuntime` + `Qwen2.5-1.5B-Instruct` OpenAI-compatible server / Cortensor Portal preset).

| # | OpenMinion Building Block | How `CortensorSentinel` Uses It | Observed Verdict on `0.1.25` | Evidence / Probe |
|---:|---|---|---|---|
| 1 | `APIRuntime.from_config_path` | Single application-owned runtime shared across coordinator, failover executor, and `subagent()` auditor; closed deterministically in `finally` | **Works reliably** (`timeout_seconds: 120`, `tool_call_strategy: "hybrid"` recommended for local GGUF servers) | `demo.py`, `sentinel_agent.py` |
| 2 | `Agent` + `forced_tools` | Coordinator (`forced_tools=["probe_endpoint_health"]`) and failover executor (`forced_tools=["stage_failover_plan"]`) guarantee verifiable tool execution | **Works**; compact 1.5B models reliably execute the forced first tool call | `P01`, `artifacts/latest_run_receipt.json` |
| 3 | `@openminion.tool` (`READ_ONLY` & `dangerous=True`) | Four typed tools: `probe_endpoint_health`, `query_incident_history`, `record_incident_verdict`, and `stage_failover_plan` | **Works**; `0.1.25` strips `task_update` before `extra="forbid"` validation | `P01`, `P04`, `src/cortensor_sentinel/tools.py` |
| 4 | `PolicyCtl` + `approval_callback` | `@tool(dangerous=True)` classifies `stage_failover_plan` as `destructive` risk and routes confirmation through `operator_approval_gate` before staging any failover file | **Works cleanly**; risk registry is restored after turn exit | `P04`, `approval_events` in receipt |
| 5 | `subagent()` bounded delegation | `subagent(coordinator, name="remediation_auditor", timeout_seconds=60)` audits SHA-256 telemetry in an isolated context (`parent_transcript_inherited=False`, `implicit_memory_write=False`) | **Works**; parent prompt and parent tools are isolated by default | `P03`, `subagent_review` in receipt |
| 6 | Shared `@tool` across `Agent` + `Handoff` / `subagent` on one `APIRuntime` | Tested passing the same `@tool` function to both parent and `Handoff` target on a shared `APIRuntime` | **Confirmed Bug (#973) -> Fixed in Upstream PR (#974)**: stock `0.1.25` raises `ToolRuntimeError: Tool already registered` | `P05`, [Issue #973](https://github.com/openminion/openminion/issues/973), [PR #974](https://github.com/openminion/openminion/pull/974) |
| 7 | Typed `output_type` (Pydantic `BaseModel`) | Verified prose-wrapped JSON object recovery (`_extract_json_object`) and `AgentOutputValidationError` contract | **Works** when model outputs JSON; schema still relies on prompt instructions | `P02` |
| 8 | Persistent `Session` continuity | Deterministic `sentinel-<sha256[:12]>` `session_id` shared between `run_triage()` and multi-turn `ask_followup()`, plus per-turn `session_id=` override | **Works** across sequential `APIRuntime` instantiations backed by SQLite session store | `P06`, `artifacts/latest_followup.json` |
| 9 | Runtime Diagnostics (`build_tool_inventory_report` & `openminion doctor --json`) | Inspects visible tool bindings at runtime and captures preflight `doctor --json` report without leaking `api_key_env` values | **Works**; secrets stay redacted (`api_key: ""`) | `artifacts/doctor_report.json` |
| 10 | Provider Neutrality (`openai` / `cortensor-portal`) | Identical Python orchestrator runs against local `llama-server` (`configs/agents.local-gguf.json`) or Cortensor Portal (`configs/agents.cortensor-portal.json`) | **Works** via `provider_config_overrides` | `configs/*.json` |

## Reproduction Commands

```bash
# 1. Run deterministic unit tests + all 6 OpenMinion 0.1.25 SDK probes
PYTHONPATH="src:." pytest -q

# 2. Run standalone SDK probe matrix and emit artifacts/openminion_probes.json
PYTHONPATH="src:." python probes/run_probes.py

# 3. Run full model-backed triage + approval gate + subagent audit + follow-up Q&A
PYTHONPATH="src:." python demo.py
```
