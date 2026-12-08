# OpenMinion 0.1.25 — Building Blocks Tested (`SpecDrift`)

This document catalogs the **8 core OpenMinion `0.1.25` SDK building blocks** (plus the `providers.openai` adapter behavior) exercised by **SpecDrift** (`v0.1.0`), what worked cleanly, what broke during live testing, and the exact upstream bug report and fix PR we submitted.

---

## Summary Matrix

| Building Block | SDK Symbol / Surface | Tested Live? | Status | Notes & Evidence |
|---|---|---|---|---|
| **Runtime & Declarative Agent** | `Agent`, `APIRuntime`, `agents.json` | Yes | **Works** | Strict schema validation rejects legacy root `provider` key cleanly with actionable `ConfigError`. |
| **Custom `@tool` Decorators** | `@tool(min_scope="READ_ONLY" / "WRITE_SAFE")` | Yes | **Works with caveats** | Smooth registration/unregistration per run; see Finding #3 on `task_entry.py` interaction with lite models. |
| **Typed Structured Output** | `Agent(..., output_type=BaseModel)` | Yes | **Works with caveats** | `SubagentVerification` validated live (`verified_count=5`, `highest_risk_item="legacy_stream_tokens"`); coordinator `DriftAuditReport` hit schema fallback on v1 when `patch_proposals` used wrong keys (schema instructions tightened in `agent_runner.py`); see Finding #4. |
| **Bounded Subagent Delegation** | `subagent(parent, name=..., output_type=..., timeout_seconds=...)` | Yes | **Works** | Clean isolated child execution & typed Pydantic handback on shared runtime. |
| **Permissions & ActionPolicy** | `approval_callback`, `WRITE_SAFE` scoping, workspace confinement | Yes | **Works** | `ActionPolicy` intercepts `WRITE_SAFE` `apply_doc_patch`; workspace confinement rejects path escapes (`../secret.md`) & non-doc writes (`.py`). |
| **Streaming Progress Events** | `Agent.run_stream(..., on_delta=...)` | Yes | **Works** | Delivered real-time turn progress events (`9` delta/lifecycle events per turn) for latency instrumentation. |
| **Durable Sessions** | `session_id` multi-turn resume across separate `Agent` contexts | Yes | **Works** | Turn 2 cleanly reopens Turn 1's SQLite session state under `OPENMINION_DATA_ROOT`. |
| **Portable Memory Bundles** | `MemoryBundle`, `export_bundle`, `save_bundle`, `load_bundle`, `import_bundle` | Yes | **BUG FOUND & FIXED** | Export/import round-trip works on valid payloads, **but malformed payloads silently corrupt `items` (`"abc"` -> `['a','b','c']`)**. Filed **[#1038](https://github.com/openminion/openminion/issues/1038)** & Fix **[PR #1039](https://github.com/openminion/openminion/pull/1039)** (`16/16` tests passing). |
| **OpenAI-Compatible Provider Adapter** | `providers.openai` + `tool_call_strategy` | Yes | **Rough Edge Found** | Non-streaming payload in `providers/openai/adapter.py:608-626` omits `"stream": false`, breaking SSE-defaulting gateways; solved via `specdrift.compat_proxy.non_stream_compat_proxy`. |

---

## Detailed Findings & Reproductions

### Finding #1 (Upstream Bug Report [#1038](https://github.com/openminion/openminion/issues/1038) + Fix PR [#1039](https://github.com/openminion/openminion/pull/1039)): `MemoryBundle.from_json()` & `export_bundle()` Silent Data Corruption
- **Where:** `src/openminion/modules/memory/portability/bundle.py`
- **What we tested:** Persisting SpecDrift contract audit baselines via `openminion.MemoryBundle` and reloading them in CI to detect regressions (`IMPROVED` / `REGRESSED` / `STABLE`).
- **What broke:**
  - `MemoryBundle.from_json('{"items": "abc"}')` silently sets `bundle.items = ['a', 'b', 'c']` instead of raising `InvalidArgumentError`.
  - `MemoryBundle.from_json('{"items": {"id": "m1"}}')` silently sets `bundle.items = ['id']`.
  - `MemoryBundle.from_json("[]")` crashes with raw `AttributeError: 'list' object has no attribute 'get'`.
  - `export_bundle("abc")` silently produces `['a', 'b', 'c']`.
- **Fix submitted:** [PR #1039](https://github.com/openminion/openminion/pull/1039) validates JSON syntax, top-level `dict`, `str` version, `list[dict]` items, and `dict` metadata, raising `InvalidArgumentError` consistently with `import_bundle()`, backed by 9 new parametrized unit tests (`16/16` green in `tests/memory/test_public_portability.py`).

### Finding #2: Non-Streaming OpenAI Adapter Omits Explicit `"stream": false`
- **Where:** `src/openminion/modules/llm/providers/openai/adapter.py` (lines 608–626 vs line 162)
- **What broke:** The streaming path explicitly sends `"stream": True`, while the non-streaming path omits `"stream"`. Against OpenAI-compatible gateways/routers that default to SSE when `stream` is omitted, OpenMinion receives `text/event-stream` and raises `ProviderError: openai response was not valid JSON`.
- **Workaround built for builders:** `specdrift.compat_proxy.non_stream_compat_proxy` (transparent local loopback shim injecting `"stream": false` only when absent).

### Finding #3: `task_entry.py` Internal Task-Context Update Rejects Lightweight Models on Tool-Bearing Agents
- **Where:** `src/openminion/modules/brain/loop/context/task_entry.py` (lines 161–174)
- **What happened:** On lightweight models (e.g., `gemini/gemini-3.5-flash-lite`), a toolless `subagent(..., output_type=SubagentVerification)` passed Pydantic validation on the first turn (`verified_count=5`), whereas a tool-bearing `Agent(..., tools=[...])` triggered `ValueError` during internal task-context initialization and returned a clarify prompt (`"I could not safely update the task conditions. Please restate the current task and its required conditions."`) before any user `@tool` could execute.
- **Impact:** Builders deploying lightweight/open-weight models on Cortensor nodes need a simplified task-entry fallback (or `skip_task_context_entry` opt-in for bounded SDK tool agents) so single-workflow agents don't stall before invoking their first `@tool`.

### Finding #4: Console Agent-Name Prefix (`"<agent_id>: "`) Collides with `output_type=BaseModel` on Clarify/Error Paths
- **Where:** `src/openminion/api/agent.py` (`_coerce_output`)
- **What happened:** When the runtime returns a non-JSON clarify reply prefixed with `<agent_id>: ...`, `_coerce_output()` raises `AgentOutputValidationError` citing `Invalid JSON` rather than surfacing the underlying `respond_kind="clarify"` decision from `raw["metadata"]`. Checking `respond_kind` before JSON coercion would give SDK callers far clearer diagnostics.

---

## Live Measured Model Benchmark (`bench/live_benchmark_results.json`)

Executed against `examples/sample_cortensor_sdk` (`5` real drift findings across all 4 drift classes) on `openminion==0.1.25`:

| Model | Turn 1 + Turn 2 Total | Stream Events | `@tool` Calls Executed | Turn 1 Structured JSON | `ActionPolicy` Approval Fired | `subagent()` Pydantic Output | Post-Patch `MemoryBundle` Diff |
|---|---:|---:|---|---|---|---|---|
| `ag/gemini-4-hydrogen-low` | `94,172 ms` | `41` | **4/4** (`run_drift_crosscheck`, `scan_repo_ast`, `scan_repo_docs`, `apply_doc_patch`) | **FALLBACK** (v1 `patch_proposals` schema mismatch; schema tightened in `v0.1.0` hardening) | **YES** (`call_apply_doc_patch_...`, `approved=True`) | **PASS** (`verified_count=5`, `highest_risk_item="legacy_stream_tokens"`) | **`IMPROVED`** (`5 → 4` findings; `--legacy-auth-mode` patched live) |
| `gemini/gemini-3.5-flash-lite` | `38,018 ms` | `9` | `0` (blocked at `task_entry.py:173` clarify) | **FALLBACK** (`clarify` string rejected by JSON parser) | N/A | **PASS** (`verified_count=5`, `highest_risk_item="legacy_stream_tokens"`) | `STABLE` (`5 → 5`, `memory_bundle.v1` exported) |
| `oc/hy4-flash-free` | — (`429`) | — | `0` (`FreeUsageLimitError`) | **FAIL** | N/A | — | — |
| `gemini/gemma-4-31b-it` | `>150,000 ms` (`TurnTimeoutError`) | — | Single-turn direct JSON probe passed (`8.8–11.2s` w/ `max_tokens>=512`); multi-step tool loop timed out | **FAIL** (`TurnTimeoutError`) | — | — | Confirmed need for direct fast-path & larger thinking-token budgets on Gemma 4 |

