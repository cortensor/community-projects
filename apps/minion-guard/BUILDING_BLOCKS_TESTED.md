# OpenMinion `0.1.26` Building Blocks Tested

Every OpenMinion SDK primitive below was exercised directly in `minion-guard` (installed `openminion==0.1.26` inside `.venv`, zero monkeypatching of core runtime).

## 1. Runtime Bootstrap & Diagnostics (`APIRuntime`)
- **`APIRuntime.from_config(config=..., home_root=..., data_root=...)`** (`src/minion_guard/agent.py`): Bootstraps isolated per-audit storage directories (`.openminion_state/`) and provider configuration cleanly.
- **`runtime.runtime_posture()`**: Inspected live runtime posture keys (`agent`, `brain_bridge_active`, `bridge_diagnostics`, `canonical_turn_path`, `canonical_turn_path_ref`, `capability_layering`, `execution_boundary_policy`, `fallback_reason`, `runtime_mode`).
- **`runtime.capability_report()` & `runtime.tool_inventory_report(readiness=True)`**: Verified via `minion-guard doctor --json` (`demo_output/doctor.json`) and unit tests (`test_collect_runtime_diagnostics_populates_posture_and_tools`), reporting `106/106` ready built-in tools on OpenMinion `0.1.26`.
- **`runtime.close()`**: Explicit resource cleanup in `try ... finally` (necessary because `APIRuntime` lacks `__enter__`/`__exit__` in `0.1.26`, tracked upstream in `#1134`).

## 2. Custom Typed Tools (`@tool` & `ActionPolicy`)
- **`@tool(..., capability_level="READ_ONLY", idempotent=True)`** (`src/minion_guard/tools.py`):
  - `scan_workspace_layout`
  - `audit_secret_hygiene`
  - `inspect_openminion_config`
  - `probe_router_health`
- **`@tool(..., capability_level="WRITE_SAFE", requires_approval=True, idempotent=False)`**:
  - `write_audit_report`: Enforced via OpenMinion's `approval_callback` gate (`ApprovalGate` in `src/minion_guard/policy.py`), recording redacted argument previews (`args_preview`) and approval/denial decisions cleanly without mutating disk when denied.

## 3. Agent Loop, Persistent Sessions, & `resume=True`
- **`Agent(name=..., agent_id=..., instructions=..., runtime=..., tools=..., session_id=...)`** (`src/minion_guard/agent.py`):
  - Live Turn 1 (`agent.run(..., approval_callback=gate)`) against `fixtures/sample_cortensor_app` using `AnthropicProviderConfig` (`claude-opus-4-6`): executed 4 tool calls (`tool_verified: "true"`), gated `write_audit_report` through `ApprovalGate`, and generated `demo_output/approved_run/audit_report.md`.
  - Live Turn 2 (`agent.run(..., session_id=session_id, resume=True)`): resumed the persistent thread (`verify-gate-allow:4f781a84d6b342889fa793ff03e036fc`) and produced a 3-bullet concrete release-blocker checklist citing `.env.sample`, `openminion.yaml`, `DEFAULT_CORTENSOR_SESSION_ID`, and missing Cortensor docs (`LICENSE`, `STATUS.md`, `RELEASE.md`, `PROJECTS.yml`).

## 4. Portable Session Memory (`MemoryBundle`)
- **`MemoryBundle`, `save_bundle`, `load_bundle`** (`openminion.modules.memory.portability`, wrapped in `src/minion_guard/agent.py`): Serialized `audit_summary` and `followup_checklist` entries into `audit_memory_bundle.json` (`version: "memory_bundle.v1"`, `item_count: 2`) and verified round-trip reload via `load_bundle()`.

## 5. Skills & Multi-Provider Config (`SKILL.md` + Config Dataclasses)
- **`skills/minion-guard-audit/SKILL.md`**: Packaged audit playbook loaded alongside OpenMinion agent configuration (`skills_dir`).
- **`AnthropicProviderConfig`, `OpenAIConfig`, `CortensorProviderConfig`** (`src/minion_guard/config.py`): Modeled OpenMinion config builders supporting `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CORTENSOR_API_KEY`, `CORTENSOR_ROUTER_URL`, and `CORTENSOR_SESSION_ID`.
