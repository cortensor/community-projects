# What We Learned — Actionable Product & SDK Feedback (`0.1.22 → 0.1.25`)

Building **CorDoctor (`v0.1.0` → `v0.2.0`)** across **OpenMinion `0.1.22` through `0.1.25`**, shipping an upstream fix PR ([`#771`](https://github.com/openminion/openminion/pull/771)), and authoring a reusable `0.1.25` manifest plugin (`plugins/cordoctor_plugin.py`) surfaced concrete, high-leverage improvements for the OpenMinion and Cortensor builder ecosystem.

---

## 1. Completed Upstream Win & Remaining High-Priority SDK Improvements

### 1.1 [Shipped in `0.1.23`] Literal Empty `storage.path` (`""`) Default Resolution
* **Outcome:** Our report [`#766`](https://github.com/openminion/openminion/issues/766) and merged Fix PR [`#771`](https://github.com/openminion/openminion/pull/771) (`3034d440`) shipped in **`openminion 0.1.23`** and remain verified in **`0.1.25`**: `storage.path=""` now resolves cleanly to `<data_root>/state/openminion.db` while preserving whitespace filenames intact.
* **Follow-up polish:** Have `openminion setup` write relative `"path": "state/openminion.db"` (or `""`) when the DB sits inside `OPENMINION_DATA_ROOT`, so newly generated `agents.json` files are immediately git-portable without absolute host paths.

### 1.2 Surface `plugin_id`, `stage`, and `reason_code` in `PluginActivationError.__str__()` (`0.1.25`)
* **Problem:** Authoring a local manifest plugin in `0.1.25` hits three strict, well-intentioned security invariants: (a) module-level `REGISTRAR = build_registrar(...)` is required, (b) external tool names must use the `plugin.<plugin_id>.` prefix, and (c) `trust_tier="local-dev"` maps to `RISK_MEDIUM` under default security policy. However, `PluginActivationError` currently renders only `"Plugin activation failed."` in tracebacks, hiding `exc.plugin_id`, `exc.stage`, and `exc.reason_code`.
* **Actionable Fix:**
  1. Include `plugin_id`, `stage`, and `reason_code` (plus a one-line remediation hint such as *"Prefix tool names with `plugin.<id>.` and export module-level `REGISTRAR` via `build_registrar()`"*) in `PluginActivationError.__str__()`.
  2. Document a minimal 20-line manifest plugin template in `openminion-app-template` so Hackathon builders can ship reusable tool plugins in minutes.

### 1.3 Wire `Agent(output_type=...)` Schema Automatically Into Turn Payloads
* **Progress in `0.1.25`:** Great improvement — `Agent._coerce_output()` in `0.1.25` now preserves the inner Pydantic `ValidationError` (`recovered_exc`) instead of masking it behind the outer `<agent_name>: ` prefix error!
* **Remaining Gap:** `_build_payload()` still does not pass `output_type.model_json_schema()` to the runtime/provider, so post-tool closure synthesis can revert to natural-language prose unless the caller manually embeds the schema in the prompt. Passing an optional `output_json_schema` field into `BrainRunner` would make `output_type` turnkey.

### 1.4 Add a Lightweight "Fast-Path" Turn Profile for Bounded SDK Tool Agents
* **Problem:** A single `Agent.run()` call with one `@tool` executes **3–8 sequential LLM round-trips** (fact extraction, planner, tool call, closure judge). Against decentralized **Cortensor Router** miners (where each completion runs precommit/commit/reveal consensus), multiplying LLM round-trips turns a 15s turn into multi-minute latency.
* **Actionable Fix:** Expose an opt-in `turn_profile="direct"` on `Agent(...)` (skipping fact-extraction and redundant closure-judge calls when `<= 4` explicit `@tool` functions or `forced_tools` are supplied), reducing a 1-tool SDK turn to **2 LLM calls**.

---

## 2. Cortensor Builder & Operational Workflow Improvements

### 2.1 [Fix PR `#1033` Open on `dev`] Align `openminion doctor`'s `probe_provider_session` With `resolve_cortensor_runtime_config()`
* **Problem:** Verified in `openminion==0.1.25` (`src/openminion/services/health/probes.py`): `_resolve_cortensor_session_candidates(config)` ignored `CORTENSOR_SESSION_ID` / `CORTENSOR_API_MODE` / `CORTENSOR_BASE_URL` set via `.env`/environment, causing `openminion doctor --json` and health probes to fail even when `CortensorProvider` worked at runtime.
* **Action Taken:** Filed maintainer-verified Issue [`#1028`](https://github.com/openminion/openminion/issues/1028) and submitted Fix PR [`#1033`](https://github.com/openminion/openminion/pull/1033) against `dev` (`openminion/openminion`), delegating `probe_provider_session()` to `resolve_cortensor_runtime_config()` via the `openminion.modules.llm` public facade (`CI/lint` green).

### 2.2 [Fix PR `#1034` Open on `dev`] Project Durable Approval Lifecycle Events in `session_timeline`
* **Problem:** Verified in `openminion==0.1.25` (`src/openminion/cli/session_timeline.py`): `build_timeline()` and `group_approval_events()` missed durable `approval.requested` and `approval.resolved` events (`kind="event"`, payload `status`/`decision`), leaving approval gates invisible in post-run session timelines.
* **Action Taken:** Filed maintainer-verified Issue [`#1029`](https://github.com/openminion/openminion/issues/1029) and submitted Fix PR [`#1034`](https://github.com/openminion/openminion/pull/1034) against `dev`, projecting both canonical approval event families into `build_timeline()` (`CI/lint` and `CI/test (3.11 & 3.12)` green).

### 2.3 Add Built-In Cortensor PoI & Timeout-Headroom Health Probes
* **Observation:** Builders running Cortensor Router v2 (`/api/v2/completions`) need to guard against three recurring failure modes: (1) `timeout_seconds < precommit_timeout_seconds + 60`, (2) intermittent `EMPTY_URN_CONTENT` miner responses, and (3) cross-round Proof-of-Inference (PoI) divergence (`poi_agreement < 0.75`).
* **Recommendation:** Incorporate CorDoctor's `plugin.cordoctor.probe_poi_sla` pattern or a native `provider.cortensor.timeout_budget` check into `openminion doctor`, and expose a helper to bridge `MemoryBundle` directly into `APIRuntime` (`runtime.export_memory_bundle()` / `runtime.import_memory_bundle()`).
