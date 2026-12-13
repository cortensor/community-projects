# Product & SDK Feedback — OpenMinion 0.1.26 & Cortensor Integration

**Tested Environment:** Python 3.12.10 on Windows 11, `openminion==0.1.26`, `pytest==9.2.0`  
**Project:** `cortensor-poi-sentinel`

Every finding below was directly observed while building and testing `cortensor-poi-sentinel` against `openminion==0.1.26` (`src/openminion/modules/llm/providers/cortensor/adapter.py`, `src/openminion/modules/brain/`, and `src/openminion/services/runtime/`). Items 1–3 have standalone automated reproduction tests in [`tests/test_sdk_findings_repro.py`](tests/test_sdk_findings_repro.py).

---

## High-Priority Bugs & Rough Edges

### 1. `CortensorProvider._resolve_api_mode()` misclassifies `/chat/completions` URLs under `api_mode="auto"`
- **Where:** `openminion/modules/llm/providers/cortensor/adapter.py` (`_resolve_api_mode`, lines 818–825)
- **Observed Behavior:** When `api_mode="auto"` (the default in `CortensorProviderConfig`) and `base_url` is set to an OpenAI-compatible Cortensor Router URL such as `http://127.0.0.1:8080/v1/chat/completions`, `path.endswith("/completions")` matches `"/chat/completions"` and routes the request to `"cortensor_completion"` instead of `"openai_chat"`.
- **Repro:** `tests/test_sdk_findings_repro.py::test_finding_automode_misclassifies_chat_completions_url`
- **Actionable Fix:** Check `if path.endswith("/chat/completions"): return "openai_chat"` *before* `if path.endswith("/completions"): return "cortensor_completion"`.

### 2. `CortensorProvider._looks_like_offchain_result_pending()` can false-positive on valid responses containing `urn:blob` + `s3` / `not found`
- **Where:** `openminion/modules/llm/providers/cortensor/adapter.py` (`_looks_like_offchain_result_pending`, lines 771–800)
- **Observed Behavior:** Even when `_response_has_text_or_tool_calls(payload)` is `True`, `_looks_like_offchain_result_pending()` falls through to scanning the entire serialized JSON payload for `"urn:blob"` combined with `"s3"`, `"not found"`, or `"no content"`. If a model legitimately discusses a Cortensor `"urn:blob"` object alongside `"s3"` or `"not found"`, `_post_with_retries()` discards the valid answer, retries 6 times, and raises `LLMCtlError("TIMEOUT", "Cortensor response remained pending after retry attempts")`.
- **Repro:** `tests/test_sdk_findings_repro.py::test_finding_offchain_pending_detector_false_positive_with_valid_text`
- **Actionable Fix:** When `_response_has_text_or_tool_calls(payload)` is `True` and `payload.get("status")` is not pending/queued, do not scan assistant answer prose for `"urn:blob"` / `"s3"` keywords — only inspect structured `error` / `status` / `urn` fields, not `choices[0].message.content`.

### 3. `CortensorProvider._build_completion_prompt()` labels a trailing `role="tool"` message as `"user:"`
- **Where:** `openminion/modules/llm/providers/cortensor/adapter.py` (`_build_completion_prompt`, lines 587–646)
- **Observed Behavior:** `current_user = messages[-1][1]` unconditionally formats the final message as `f"user: {current_user.strip()}"` even when `messages[-1].role` is `"tool"` (which happens immediately after local tool execution in a multi-step turn).
- **Repro:** `tests/test_sdk_findings_repro.py::test_finding_completion_prompt_labels_trailing_tool_message_as_user`
- **Actionable Fix:** Preserve the role of `messages[-1]` (e.g., `"tool_result:"` or `"assistant:"` when `messages[-1].role == "tool"`) rather than hardcoding `"user:"`.

### 4. `ClosureJudgment.final_answer` breaks if `submit_output` argument parser coerces JSON-looking strings into `dict`
- **Where:** `openminion/modules/brain/schemas/closure.py` + `modules/brain/adapters/llm/runtime.py` (`_extract_structured_output`)
- **Observed Behavior:** When an `Agent(..., output_type=PoIAuditVerdict)` instructs the model to return pure JSON (`{"verdict": "PASS", ...}`) and the `ClosureJudgment` judge passes that JSON string as `final_answer` inside `submit_output(...)`, the runtime's tool-call argument normalizer can parse the JSON string inside `arguments["final_answer"]` into a `dict`. `ClosureJudgment` declares `final_answer: str | None`, so Pydantic validation fails with `act_closure_unverified` (`closure_judge_exception`). Wrapping prose around the JSON object triggers `Agent._coerce_output`'s `_extract_json_object` fallback, but raw JSON strings in `final_answer` should not be double-parsed into dicts.
- **Actionable Fix:** In `_normalize_structured_submit_output_payload()` (or `_extract_structured_output()`), serialize `dict` back to JSON string when the target Pydantic field annotation is `str | None` (e.g., `ClosureJudgment.final_answer`).

---

## Architecture & DX Observations

### 5. Single-turn `Agent.run()` amplifies decentralized inference calls (6–7 LLM calls per 1-tool turn)
- **Observed:** A single `Agent.run(..., tools=[...], forced_tools=[...])` with one tool invocation issued **7 HTTP calls** to the provider (`entry` -> `UserMessageCandidateReport`, `act`, `freshness_classify` -> `FreshnessContract`, `act` continuation, `reflect` -> `FinalizationStatus`, `act` finalization, `judge` -> `ClosureJudgment`).
- **Impact on Cortensor:** On a decentralized inference network where each completion traverses miner routing and precommit timeouts, 6–7 sequential LLM round-trips per user turn multiplies end-to-end latency and token cost.
- **Suggestion:** Add a `fast_turn` / `single_pass_closure` profile flag on `AgentProfileConfig` (or `Agent(..., lightweight=True)`) that disables speculative `UserMessageCandidateReport` and `FreshnessContract` LLM calls when the caller explicitly passes `tools=[...]` and `output_type=...`.

### 6. Ergonomics for attaching caller-owned `@tool`s to `APIRuntime.submit_turn()`
- **Observed:** `Agent(tools=[my_tool])` smoothly registers temporary tools and exposure profiles, whereas `APIRuntime.submit_turn()` has no `tools=` parameter on `submit_turn` / `APIRuntime`, requiring callers who want both custom `@tool`s and `RuntimeTurnHandle.stream()` to manually call `tool_family_spec()`, `exposure_service.register_profiles()`, and `derive_tool_specs()`.
- **Suggestion:** Add an `APIRuntime.register_tools(tools: Sequence[ToolInput])` public helper (or `Agent.submit_turn(...)` returning `RuntimeTurnHandle`) so streaming callers never need internal `openminion.modules.tool.framework` imports.

### 7. Windows `asyncio.new_event_loop()` loopback dependency & synchronous SQLite bootstrap
- **Observed:** On Windows, `gateway_call._run_coro_sync` calls `asyncio.new_event_loop()` per turn (creating a loopback `socketpair`) and `APIRuntime.from_config(...)` runs 10 synchronous memory SQLite migrations + Alembic baseline checks (~1–2s cold start).
- **Suggestion:** Document the Windows loopback requirement in `docs/getting-started.md` and consider lazy/cached migration checks when reusing `data_root`.

---

## What Worked Very Well

- **`APIRuntime.from_config(config=..., home_root=..., data_root=...)`:** Cleanly isolates all SQLite state, telemetry, and memory stores per test without touching `~/.openminion`.
- **`@tool(min_scope="READ_ONLY", idempotent=True)` vs `WRITE_SAFE`:** Action-policy risk classification works out-of-the-box and cleanly gates mutating tools via `approval_callback` and `handle.resolve_approval()`.
- **`subagent(...)` bounded context & `Agent` `resume=True`:** Isolated child context with explicit `timeout_seconds` and `thread_id` continuity across `Agent` instances worked reliably on the first attempt.
- **`openminion.turn-stream.v1`:** Monotonic `sequence`, structured `approval` phase payloads (`requested` -> `resolved`), and `idempotency_key` deduplication/conflict rejection behaved exactly as documented in `API_COMPATIBILITY.md`.
