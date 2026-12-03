# Building Blocks Tested — OpenMinion `0.1.25` Audit

This engineering log documents every OpenMinion `0.1.25` (`https://github.com/openminion/openminion`) building block we inspected and exercised while building **Cortensor OpenMinion Verifier** for Cortensor Hackathon #5.

Every finding below is grounded in direct inspection of upstream `openminion` (`OPENMINION_VERSION = "0.1.25"` in `src/openminion/base/version.py`) and verified against our multi-node Proof-of-Inference (PoI) verification workload.

---

## Executive Scorecard

| # | Building Block | Upstream Source Reference | Status | Score | Key Takeaway |
|---|---|---|---|---|---|
| 1 | `openminion.Agent` | `src/openminion/api/agent.py#L66-L456` | **VERIFIED** | 92/100 | Clean context manager & run-scoped tool lifecycle; minor JSON extraction edge case at L443-456. |
| 2 | `openminion.tool` (`@tool`) | `src/openminion/tools/decorator.py#L181-L352` | **VERIFIED** | 95/100 | Excellent declarative `min_scope="READ_ONLY"`, `idempotent=True`, and injective exposure profile IDs. |
| 3 | `APIRuntime` & `RuntimeTurnHandle` | `src/openminion/api/runtime.py#L35-L182`, `services/runtime/ingress/types.py#L80-L111` | **VERIFIED** | 90/100 | Strong `openminion.turn-stream.v1` contract (`status`, `approval`, `final_text`) and exact idempotency keys. |
| 4 | `Handoff` & `subagent()` | `src/openminion/api/handoff.py#L23-L321` | **ROUGH_EDGE** | 76/100 | Strong `SubagentRunContext` isolation, but `build_delegate_tool()` drops parent `cancel_event`/`timeout_seconds`/`approval_callback`. |
| 5 | `CortensorProvider` URL Mode Classifier | `src/openminion/modules/llm/providers/cortensor/adapter.py#L818-L825` | **BUG_FOUND** | 45/100 | `path.endswith("/completions")` misclassifies `/v1/chat/completions` as `cortensor_completion`. |
| 6 | `CortensorProvider` Parallel Session Fan-out | `src/openminion/modules/llm/providers/cortensor/adapter.py#L314-L355`, `config.py#L30-L79` | **BUG_FOUND** | 52/100 | `CORTENSOR_SESSION_PARALLEL_REQUESTS` is parsed into config but unused in `_complete_via_completion_mode()`. |
| 7 | `CortensorProvider.healthcheck()` | `src/openminion/modules/llm/providers/cortensor/adapter.py#L913-L915` | **BUG_FOUND** | 40/100 | Hardcoded stub (`del config; return {"ok": True}`) — gives false-positive readiness. |
| 8 | `CortensorProvider` `max_tokens` Floor & Prompt Builder | `src/openminion/modules/llm/providers/cortensor/adapter.py#L587-L674` | **ROUGH_EDGE** | 65/100 | Forces `max_tokens >= 4096` unconditionally; `_build_completion_prompt()` labels trailing `tool` messages as `user:`. |
| 9 | Cortensor Empty / URN Classifier | `src/openminion/modules/llm/providers/cortensor/response_payloads.py#L85-L114` | **ROUGH_EDGE** | 68/100 | Matching `"task_id"` in `str(response_payload)` causes false-positive `EMPTY_URN_CONTENT` retries. |
| 10 | Setup Catalog & Core Packaging | `src/openminion/modules/llm/setup_catalog.py#L129-L153`, `pyproject.toml#L10-L49` | **ROUGH_EDGE** | 72/100 | Model name mismatch (`oss-20b` vs `gpt-oss-20b`) and 16 heavy CLI/UI core dependencies on headless SDK installs. |

---

## Detailed Module-by-Module Notes

### 1. `openminion.Agent` (`src/openminion/api/agent.py`)
- **What we tested**: Context-manager lifecycle (`with Agent(...) as agent`), run-scoped tool registration & cleanup (`_register_tools_for_run` / `_unregister_tools`), typed `output_type` coercion (`_coerce_output`), `approval_callback`, `cancel_event`, and `AgentRunResult` metadata/stats propagation.
- **What worked cleanly**:
  - `Agent` rejects ambiguous `runtime=` + `config_path=` combinations up front (`L86-87`).
  - Run-scoped temporary tool registration uses `ExitStack` + rollback on registration failure (`L216-237`), ensuring clean isolation between verification turns.
  - Canonical `body` enforcement (`L362-363`) prevents silent fallback to malformed keys.
- **Edge case found**:
  - `_extract_json_object(text)` (`L443-456`) returns the **first** decodable JSON dictionary in `text`. When a small decentralized model (such as `oss-20b` / `gpt-oss-20b`) quotes an inline config snippet `{"threshold": 10000}` in prose before outputting its final schema JSON `{"verdict": "...", "confidence": 0.94, ...}`, `_coerce_output()` raises `AgentOutputValidationError` without scanning subsequent JSON blocks.
  - **Our workaround in `agent/sdk_bridge.py`**: `_extract_json_objects()` collects all top-level decodable JSON objects and validates candidates in reverse order so the final structured payload succeeds cleanly.

### 2. `openminion.tool` Decorator (`src/openminion/tools/decorator.py`)
- **What we tested**: `@tool(min_scope="READ_ONLY", idempotent=True, tags=...)` across our 4 verifier primitives (`dispatch_cortensor_node`, `compute_poi_consensus`, `grade_output_rubric`, `flag_outlier_nodes`).
- **What worked cleanly**:
  - Declaring `min_scope="READ_ONLY", idempotent=True` cleanly separates read-only PoI verification tools from write-safe actions so operators are not spammed with redundant confirmations.
  - `_user_tool_exposure_profile_id()` (`L162-178`) injectively escapes characters (`_` → `__`, punctuation → `_x<hex>_`), eliminating profile collisions between similarly named tools.
  - `_resolve_postponed_annotations()` (`L21-50`) handles `from __future__ import annotations` properly and surfaces an actionable `TypeError` on unresolvable annotations.

### 3. `APIRuntime` & `RuntimeTurnHandle` (`src/openminion/api/runtime.py`, `ingress/types.py`)
- **What we tested**: `APIRuntime.submit_turn()`, `openminion.turn-stream.v1` chunk sequencing (`status`, `approval`, `final_text`), `idempotency_key` deduplication vs conflict rejection, and `RuntimeTurnHandle.resolve_approval()`.
- **What worked cleanly**:
  - `API_COMPATIBILITY.md` and `docs/building-agentic-applications.md` clearly draw the boundary between application state and runtime state.
  - Monotonic `sequence` numbering and `resolve_approval()` strict validation (`allow_once` | `deny`, raising `ValueError` on invalid strings while keeping the approval pending) are production-grade ergonomics.

### 4. `Handoff` & `subagent()` (`src/openminion/api/handoff.py`)
- **What we tested**: Spawning 5 bounded child `subagent()` workers (`miner_probe_0..4`) sharing the parent `APIRuntime`, plus delegating final quorum sign-off to `rubric_auditor` via `Handoff(target=auditor, name="transfer_to_rubric_auditor")` with `forced_tools` + `approval_callback`.
- **What worked cleanly**:
  - `SubagentRunContext` (`L23-116`) enforces strict invariants: isolated transcript (`parent_transcript_inherited=False`), no implicit memory writes, explicit `tool_allowlist`, and bounded `timeout_seconds`.
  - `_validate_unique_resolved_names()` (`L201-218`) catches duplicate handoff names early before registration.
- **Rough edges found**:
  - `build_delegate_tool()` (`L168-181`) invokes `handoff.target.run(message)` without forwarding the parent turn's `cancel_event`, remaining `timeout_seconds`, or `approval_callback`. A cancelled coordinator turn can leave a delegated peer agent still waiting on a slow Cortensor router completion.
  - Calling `subagent(..., memory_posture="read_only_bounded")` directly raises `ValueError("developer subagent memory grants are not bound in v1")` (`L292-293`) without pointing developers to the supported `memory=DelegatedMemoryReadRequest(...)` parameter.

### 5. `CortensorProvider` URL Mode Classifier (`src/openminion/modules/llm/providers/cortensor/adapter.py#L818-L825`)
- **What we tested**: Configuring `CORTENSOR_API_URL` for both Cortensor Portal (`https://api.cortensor.app/v1` and `https://api.cortensor.app/v1/chat/completions`) and direct Cortensor Router (`http://127.0.0.1:8080/api/v2/completions`) under `api_mode="auto"`.
- **Bug found**:
  - Line 823 executes `if path.endswith("/completions"): return "cortensor_completion"`.
  - Any OpenAI-compatible Portal URL that includes `/chat/completions` ends with `"/completions"` and is **misclassified as `cortensor_completion`**, immediately failing with `INVALID_ARGUMENT: cortensor completion mode requires at least one valid session id`.
  - **Our fix in `agent/cortensor_client.py`**: explicitly check `if path.endswith("/chat/completions"): return "openai_chat"` before checking `path.endswith("/completions")`. Verified in `tests/test_verifier.py::test_url_mode_classifier_fixes_portal_chat_completions_bug`.

### 6. `CortensorProvider` Parallel Session Fan-out (`adapter.py#L314-L355`, `config.py#L30-L79`)
- **What we tested**: Multi-node Proof-of-Inference verification across 5 Cortensor session IDs (`CORTENSOR_SESSION_IDS=101,102,103,104,105` and `CORTENSOR_SESSION_PARALLEL_REQUESTS=5`).
- **Bug / Gap found**:
  - `resolve_cortensor_runtime_config()` (`config.py#L30-32, L53-56, L76`) carefully parses `CORTENSOR_SESSION_PARALLEL_REQUESTS`.
  - However, `CortensorProvider._complete_via_completion_mode()` (`adapter.py#L314-349`) iterates `for session_id in candidates:` **strictly sequentially** and returns on the first success — `session_parallel_requests` is never referenced anywhere in `adapter.py`.
  - For Proof-of-Inference workflows that require `N >= 3` independent miner completions for the same prompt, sequential calls multiply wall-clock latency by `N×`.
  - **Our fix in `agent/cortensor_client.py`**: `query_nodes_parallel()` uses `ThreadPoolExecutor(max_workers=session_parallel_requests)` to fan out across all selected sessions concurrently.

### 7. `CortensorProvider.healthcheck()` (`adapter.py#L913-L915`)
- **What we tested**: Readiness verification before launching multi-node PoI jobs.
- **Bug found**:
  - `healthcheck()` is a 2-line stub: `del config; return {"ok": True, "provider": self.name}`.
  - It never validates that `CORTENSOR_API_KEY` exists for Portal mode, never verifies `session_ids` for direct Router completion mode, and never probes `/health`.
  - **Our fix in `agent/cortensor_client.py`**: `CortensorClient.healthcheck(probe_network=...)` validates URL/mode/session/key invariants and optionally performs a bounded HTTP GET `/health` latency probe.

### 8. `CortensorProvider` `max_tokens` Floor & Prompt Builder (`adapter.py#L587-L674`)
- **What we tested**: Bounded JSON verification probes (`max_tokens=512`) and multi-turn tool-loop prompt serialization.
- **Rough edges found**:
  - `_resolve_max_tokens()` (`L648-674`) clamps every request to `_DEFAULT_MAX_TOKENS_FLOOR = 4096` via `return max(resolved, min_tokens)`. Even when a developer explicitly requests `max_output_tokens=256` for fast PoI verification, the adapter sends `max_tokens=4096` (or `6144`/`8192` when `input_tokens_estimate >= 8000`), needlessly increasing miner precommit latency and timeout risk.
  - `_build_completion_prompt()` (`L587-646`) unconditionally treats `messages[-1]` as `current_user` (`L608`) and formats it as `user: ...`, even when the final message in a tool-calling loop was a `tool` output remapped to `assistant` at `L599-600`.

### 9. Cortensor Empty / URN Response Classifier (`response_payloads.py#L85-L114` & `adapter.py#L160-L181`)
- **What we tested**: Handling Cortensor's asynchronous off-chain URN pending states vs genuine empty completions.
- **Rough edges found**:
  - `_raise_empty_cortensor_response()` (`response_payloads.py#L92`) checks `if "urn:" in response_str or "task_id" in response_str:`. Because many Cortensor Router responses include a `task_id` field even on synchronous empty completions or refusals, this triggers false-positive `EMPTY_URN_CONTENT` classification and 6 wasted polling retries.
  - Furthermore, in `adapter.py#L160-181`, when `api_mode == "cortensor_completion"` encounters `EMPTY_URN_CONTENT` under `configured_api_mode == "auto"`, it immediately falls back to `_complete_via_openai_chat_mode()` (posting to `/api/v2/chat/completions`) without backing off or retrying the completion endpoint first.

### 10. Setup Catalog & Core Dependency Footprint (`setup_catalog.py#L129-L153`, `pyproject.toml#L10-L49`)
- **What we tested**: Onboarding via `setup_catalog.py` presets and containerizing a lightweight Python verifier agent.
- **Rough edges found**:
  - `cortensor-portal` recommends `("oss-20b",)` with `timeout_seconds=480`, whereas `cortensor-router` recommends `("gpt-oss-20b",)` with `timeout_seconds=None`.
  - `openminion` requires `Python >= 3.11` and installs 16 mandatory core dependencies (including `Pillow`, `alembic==1.18.4`, `prompt-toolkit`, `send2trash`, `rich`, `typer`, `sophiagraph`) even for headless server/CI agents that only need `openminion.Agent` + `openminion.tool` + `httpx` + `pydantic`.
