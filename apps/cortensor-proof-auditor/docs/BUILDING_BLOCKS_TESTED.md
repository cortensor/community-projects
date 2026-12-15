# OpenMinion `0.1.27` Building Blocks Tested

Every building block below was exercised directly inside `apps/cortensor-proof-auditor` on **Windows 11 / Python `3.12.0` / `openminion==0.1.27`** with **local `ollama` `0.40.22` (`qwen2.5:1.5b`)** — 0 USD spend, zero cloud API keys required.

## Building-Block Verification Matrix

| Building Block | SDK Surface Used | Status | Measured Result / Notes |
|---|---|---|---|
| **Isolated Runtime Bootstrap** | `OpenMinionConfig`, `AgentProfileConfig`, `APIRuntime.from_config(config, home_root, data_root)` | PASS (with config note) | Cleanly initializes SQLite memory migrations (`v1`–`v10`), Alembic `0001_baseline` + `0002_blockchain_confirmations`, and `openminion.db` inside explicit isolated workspace. Requires populating `cfg.agents` + `cfg.default_agent` (see Finding #1). |
| **Custom Tools (`@tool`)** | `@tool(name, description, dangerous, idempotent, tags, capabilities)` | PASS | Registered 3 custom tools (`scan_workspace_rules`, `inspect_project_manifest`, `write_audit_report`) alongside 106 built-in OpenMinion tools (`tool.contract_drift=clean`). |
| **Permission & Action Policy** | `ActionPolicyConfig(mode="auto", default_action="require_confirm", allow_read_only_without_prompt=True)` + `approval_callback` | PASS | Read-only audit tools (`dangerous=False, idempotent=True`) separated from filesystem writes (`write_audit_report`, `dangerous=True`). `execution_boundary_policy` active (`max_calls_per_run=160`, `max_calls_per_tool=80`). |
| **Durable Sessions** | `SessionStore` + `Agent.run(..., session_id="hackathon5-live-01")` | PASS | Session persisted in isolated `data/state/openminion.db`; `result.session_id == "hackathon5-live-01"`. |
| **Local Provider (`ollama`)** | `OllamaProviderConfig(model="qwen2.5:1.5b", base_url="http://127.0.0.1:11434")` | PASS (with prefix note) | Live HTTP `200 OK` against `POST http://127.0.0.1:11434/api/chat` (`requires_credential: false`). Requires bare model tag `"qwen2.5:1.5b"` (not `"ollama/qwen2.5:1.5b"`, see Finding #3). |
| **Forced Tools Enforcement** | `Agent(..., forced_tools=["scan_workspace_rules", "inspect_project_manifest"])` + `enforce_required_tool_call=True` | FRICTION | On `ollama` (`tool_call_strategy="fallback"`) with `qwen2.5:1.5b`, `Agent.run()` returned `run_state="completed"` with `llm_calls=3` and **`tool_calls=0`** — the small model narrated tool results without executing them, proving why deterministic ground-truth verification + hard `tool_calls > 0` enforcement are critical (see Finding #4). |
| **Runtime Diagnostics** | `runtime_posture()`, `capability_report()`, `capability_runtime_diagnostics()`, `tool_inventory_report()`, `model_connection_catalog()` | PASS | All 5 diagnostic methods returned structured JSON reports; verified `runtime_mode="brain"`, `brain_bridge_active=True`, `provider_selected="ollama"`, `plugins_enabled=["validate"]`. |

## Measured Live Run Telemetry (`proof-auditor run`)

Command executed:

```powershell
$env:PYTHONPATH = "src"
python -m proof_auditor.cli run . `
  --provider ollama `
  --model qwen2.5:1.5b `
  --session-id hackathon5-live-01 `
  --timeout 120 `
  --json
```

Observed output metadata:

- **OpenMinion Version:** `0.1.27`
- **Provider / Model:** `ollama` / `qwen2.5:1.5b` (local `http://127.0.0.1:11434`)
- **Run ID:** `fd2f9d266891475685a6b50ab9d37ad1`
- **Session ID:** `hackathon5-live-01`
- **Run State:** `completed`
- **LLM Calls:** `3`
- **Tool Calls / Tool Errors:** `0` / `0` *(flagged as Finding #4 — forced tool enforcement gap on small local models)*
- **Tokens:** `4,406` input / `676` output
- **Duration:** `76,044 ms` (local CPU inference)
- **Automated Test Suite (`pytest -v`):** `6 passed in 14.65s`
