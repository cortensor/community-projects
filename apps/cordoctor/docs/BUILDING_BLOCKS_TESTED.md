# Building Blocks Tested — CorDoctor on OpenMinion `0.1.22 → 0.1.25`

This document records every **OpenMinion `0.1.x` Python SDK** and CLI surface exercised while building, upgrading, and verifying **CorDoctor (`v0.1.0` → `v0.2.0`)**, including cross-version re-verification on **`openminion==0.1.25`** (released 2026-12-03) and the lifecycle of our merged upstream fix PR [`OpenMinion/openminion#771`](https://github.com/openminion/openminion/pull/771).

---

## 1. Summary Matrix of OpenMinion `0.1.25` Building Blocks Exercised (14 Surfaces)

| Building Block | Public Symbol / CLI Surface Used | Where Used in `CorDoctor` | Verdict (`0.1.25`) |
| :--- | :--- | :--- | :--- |
| **Application Runtime** | `APIRuntime.from_config_path()`, `runtime_posture()`, `capability_report()`, `capability_runtime_diagnostics()`, `tool_inventory_report()` | `src/cordoctor/engine.py` (`CorDoctorEngine`) | **Passed** — `storage.path=""` crash fixed upstream in `0.1.23+` via our merged PR `#771` |
| **Declarative Agent & Streaming** | `Agent`, `Agent.run()`, `Agent.run_stream(on_delta=...)`, `AgentRunResult` | Stages 1, 3, 4a, 4b | **Passed** — multi-call turn amplification still observable |
| **Submitted Turn Stream Handle** | `APIRuntime.submit_turn()`, `RuntimeTurnHandle.stream()`, `TurnChunk`, `TurnResponse` | `CorDoctorEngine.runtime_xray(run_stream_probe=True)` | **Passed** — typed chunk stream verified live |
| **Structured Tools & Scopes** | `@tool(min_scope="READ_ONLY", idempotent=True)` vs `@tool(min_scope="WRITE_SAFE", dangerous=True)` | `src/cordoctor/tools.py` (6 read-only tools including `probe_cortensor_poi_sla` + 1 write-gated remediation tool) | **Passed** — crisp policy separation under `action_policy` |
| **Manifest Plugin System (`0.1.25`)** | `Plugin`, `ToolDecl`, `ToolFamilySpec`, `build_registrar`, `REGISTRAR`, `discover_plugin_manifests(verify_checksums=True)`, `OPENMINION_PLUGIN_PATHS` | `plugins/cordoctor_plugin.py` + `plugins/cordoctor_plugin.manifest.json` (`plugin.cordoctor.*`) | **Passed after discovering 3 undocumented contract rules (Finding 6)** |
| **Permissions & Approval Gate** | `approval_callback`, `action_policy` (`allow_once` vs `deny`), `respond_kind="policy_confirmation_prompt"` | Stage 4a (`apply_workspace_remediation` + signed `router_quarantine.json`) | **Passed** — verified live on both `allow_once` and `deny` paths |
| **Delegation (`subagent`)** | `subagent(parent, name=..., instructions=..., output_type=..., timeout_seconds=...)` | Stage 2 (`cortensor_security_auditor` bounded specialist) | **Passed** — clean isolation and parent model inheritance |
| **Sessions & Continuity** | Shared `session_id` across multi-stage turns (`APIRuntime.sessions`) | Shared `cordoctor-<id>` session across Stages 1, 3, 4a, 4b | **Passed** — reliable SQLite `SessionStore` continuity |
| **Session Timeline (`0.1.25` `#892`)** | `openminion.cli.presentation.session_timeline` (`build_timeline`, `timeline_payload`) | `CorDoctorEngine.inspect_session_timeline()` + HTML Workbench | **Passed** — structured per-session timeline extracted cleanly |
| **Durable Approvals & Audit (`0.1.25` `#911/#914`)** | `openminion.modules.session.approval.group_approval_events`, `APIRuntime.durable_audit_log` (`ControlPlaneAuditLog`) | `CorDoctorEngine.inspect_session_timeline()` & `runtime_xray()` | **Passed** — `ControlPlaneAuditLog` active on runtime boot |
| **Portable Memory** | `MemoryBundle`, `save_bundle`, `load_bundle`, `export_bundle`, `import_bundle` | `src/cordoctor/memory_store.py` (`IncidentRunbookStore`) | **Passed** — recurring signature matching verified (`rb-895e60f6`) |
| **Structured Pydantic Output** | `Agent(..., output_type=DoctorReport \| SecurityAuditSummary \| VerificationReport)`, `AgentOutputValidationError` | Stages 2, 3, and 4b | **Improved in `0.1.25`** — `_coerce_output` now preserves inner `ValidationError` |
| **Provider & Cortensor PoI/SLA** | `openai`, `cortensor-portal`, `cortensor-router`, `probe_cortensor_poi_sla`, `CortensorRouterSimulator` | `src/cordoctor/router_sim.py`, `src/cordoctor/tools.py`, `configs/agents.example.json` | **Passed** — detects `POI_CONSENSUS_DRIFT`, `EMPTY_URN_CONTENT`, and `SLA_BREACH` |
| **Diagnostics & Telemetry** | `AgentRunResult.stats` (`llm_calls`, `tool_calls`, `input_tokens`, `output_tokens`, `duration_ms`), `openminion doctor --json` | `TurnMetric` table in `cli.py`, `evidence/*.json`, `docs/index.html` | **Passed** — `probe_provider_session` env gap still open (Finding 5) |

---

## 2. What Worked Well in `openminion==0.1.25`

1. **Upstream Fix PR `#771` Verified Shipped in `0.1.23 → 0.1.25`:**
   Our merged PR [`OpenMinion/openminion#771`](https://github.com/openminion/openminion/pull/771) (`3034d440`, from Issue [`#766`](https://github.com/openminion/openminion/issues/766)) shipped in official PyPI release **`openminion 0.1.23`**. Re-testing in `0.1.25` confirms `resolve_database_path("")` cleanly resolves to `<data_root>/state/openminion.db` while preserving whitespace filenames (`"   "`) intact.
2. **Crisp Read-Only vs `WRITE_SAFE` + `dangerous=True` Policy Enforcement:**
   Decorating 6 diagnostic/PoI probe tools with `@tool(min_scope="READ_ONLY", idempotent=True)` allows automatic execution without prompting, while `@tool(min_scope="WRITE_SAFE", dangerous=True)` on `apply_workspace_remediation` deterministically halts at `approval_callback` for both config healing and SHA-256 signed `router_quarantine.json` creation.
3. **Native Declarative Plugin Registration (`ToolFamilySpec` + `build_registrar`):**
   Once the manifest contract is satisfied, setting `OPENMINION_PLUGIN_PATHS=<repo>/plugins` and `"enabled_plugins": ["validate", "cordoctor"]` verifies the SHA-256 module checksum and mounts `plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla` directly inside `APIRuntime.tool_inventory_report(readiness=True)`.
4. **Native `0.1.25` Session Timeline & Durable Audit Log:**
   `APIRuntime.sessions` (`list_messages`, `list_events`) feeds `build_timeline` / `timeline_payload` directly, while `APIRuntime.durable_audit_log` (`ControlPlaneAuditLog`) is initialized out of the box—allowing CorDoctor to export verifiable, audit-grade JSON & HTML receipts.

---

## 3. Bugs & Rough Edges Found (Cross-Version `0.1.22 → 0.1.25` Audit)

### Finding 1 (Original Bug — **FIXED & SHIPPED in `0.1.23` via our PR `#771`**): `storage.path = ""` Crashed `APIRuntime.from_config_path()` with `sqlite3.OperationalError`
* **Original Version:** `openminion==0.1.22` (`src/openminion/modules/storage/runtime/sqlite.py`, `resolve_database_path`)
* **Status in `0.1.25`:** **Resolved & Shipped!** Reported by `@pandu926` in [`OpenMinion/openminion#766`](https://github.com/openminion/openminion/issues/766), confirmed in scope by `wireindevice`, implemented with full config-to-storage bootstrap regression tests in [`OpenMinion/openminion#771`](https://github.com/openminion/openminion/pull/771) (`18/18` CI jobs green, merged `2026-11-16` as `3034d440`), and released in **`openminion 0.1.23`**. Verified live in `tests/test_cordoctor.py::test_upstream_pr_771_empty_storage_path_fix_shipped_in_openminion_0_1_23_plus`.

---

### Finding 2 (`0.1.22` Bug — **Partially Fixed in `0.1.25`**): `Agent(output_type=Model)` Schema Injection & Inner Pydantic Validation Errors
* **Status in `0.1.25`:**
  - **Fixed in `0.1.25`:** `Agent._coerce_output()` now reassigns `error = recovered_exc` when validating extracted JSON blocks, so inner Pydantic field errors are no longer masked behind outer `"cordoctor: "` prefix `json_invalid` errors!
  - **Still Present in `0.1.25`:** `Agent._build_payload()` still does not automatically inject `output_type.model_json_schema()` or `response_format` into tool-calling turns, so explicit schema hints in synthesis prompts remain necessary for reliable structured output.

---

### Finding 3 (Rough Edge — **Still Present in `0.1.25`**): Multi-Call Turn Amplification (`3–8` LLM HTTP Requests per Single `Agent.run()`)
* **Observed Telemetry:** A single `Agent.run()` turn with 1 `READ_ONLY` `@tool` still triggers `3–8` sequential LLM round-trips (fact extraction + planner + tool call + closure judge). On higher-latency decentralized Cortensor Router miners, default `gateway.api_turn_timeout_seconds=45` risks `TurnTimeoutError`. CorDoctor audits and raises `api_turn_timeout_seconds >= 120s`.

---

### Finding 4 (Runtime Planner Rough Edge — **Verified Workaround in `0.1.25`**): `complex_request_plan_policy` vs `forced_tools`
* Passing many granular `@tool` functions with an open-ended prompt can trigger `BrainRunner`'s multi-step plan failure (`"The task-condition update failed"`). Providing a focused composite tool (`inspect_workspace_bundle`) with a direct imperative prompt executes `tool_calls=1` deterministically across both `0.1.22` and `0.1.25`.

---

### Finding 5 (CLI / Health Probe Bug — **Still Reproducible in `0.1.25`**): `probe_provider_session` Ignores `CORTENSOR_SESSION_ID` Set via `.env` / Environment
* **Affected Version:** Verified still present in **`openminion==0.1.25`** (`src/openminion/services/health/probes.py`, `_resolve_cortensor_session_candidates`).
* **Root Cause:** `_resolve_cortensor_session_candidates(config)` reads only `config.providers.cortensor.session_id` / `session_ids` / `dedicated_session_ids` / `ephemeral_session_ids` directly without calling `resolve_cortensor_runtime_config(config)`. Consequently, builders who follow secret-hygiene best practices by storing `CORTENSOR_SESSION_ID` in `.env` get a false-negative `provider.cortensor.session_id` failure from `openminion doctor --json` even though `CortensorProvider` honors the env var at runtime.

---

### Finding 6 (**NEW in `0.1.25`** — Manifest Plugin Activation DX Trap): Opaque `PluginActivationError` Messages & Undocumented `plugin.<id>.` Namespace Requirement
* **Affected Version:** `openminion==0.1.25` (`src/openminion/services/runtime/errors.py`, `services/runtime/plugins/registry.py`, `modules/tool/bootstrap/registration.py`).
* **Observed Behavior while Building `plugins/cordoctor_plugin.py`:**
  1. When `APIRuntime.from_config_path()` rejects a local manifest plugin for *any* reason—missing `REGISTRAR`, disallowed `trust_tier="local-dev"` (`RISK_MEDIUM`), or wrong tool prefix—`str(PluginActivationError)` prints only **`"Plugin activation failed."`** without printing `exc.plugin_id`, `exc.stage`, or `exc.reason_code` (`unbound_tool_contribution`, `namespace_invalid`, etc.). Builders must read OpenMinion's internal source to diagnose why activation failed.
  2. External plugins defining `Plugin.register_tools()` without a module-level `REGISTRAR = build_registrar(ToolFamilySpec(...))` fail with `stage="tool_registration", reason_code="unbound_tool_contribution"`.
  3. External tool names **must** start with `plugin.<plugin_id>.` (`_validate_external_plugin_ownership`, line 199 of `registration.py`); using `<plugin_id>.<tool>` fails with `namespace_invalid`.
  4. Default `trust_tier="local-dev"` maps to `RISK_MEDIUM` (`derive_plugin_activation_risk`) and is denied under default `APIRuntime` policy, whereas `trust_tier="verified"` + `provenance.verified=true` + `provenance.publisher` + `sha256` checksum maps to `RISK_LOW` and activates cleanly.
* **Workaround in CorDoctor:** `plugins/cordoctor_plugin.py` exports `REGISTRAR = build_registrar(CORDOCTOR_FAMILY)` with `plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla`, paired with a verified SHA-256 `cordoctor_plugin.manifest.json`, verified by `tests/test_cordoctor.py::test_manifest_plugin_discovery_checksum_and_apiruntime_mount`.
