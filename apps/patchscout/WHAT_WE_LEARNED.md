# What We Learned Testing OpenMinion `0.1.24`

PatchScout was built and executed end-to-end against `openminion==0.1.24` across **two live providers** — **OpenAI (`gpt-4.1-mini`)** and **Google Gemini (`gemini-flash-lite-latest`)** — exercising `APIRuntime`, `Agent`, `@tool(min_scope="READ_ONLY")`, `forced_tools`, `output_type=BaseModel`, durable `session_id` / `thread_id` routing, `Handoff` + `approval_callback`, `subagent()`, `provider_capability_matrix()`, and `openminion doctor --check-turn`.

Below are the concrete wins, **six reproducible SDK rough edges** with exact module locations and runtime evidence, and actionable engineering suggestions for the OpenMinion team.

---

## What Worked Very Well

1. **Application-owned `APIRuntime` lifecycle:** Sharing one `APIRuntime.from_config_path(...)` cleanly across five distinct `Agent` context managers (`patchscout_scanner`, `patchscout_verdict`, `patchscout_memory_check`, `triage_coordinator` / `remediation_writer`, and `release_lead` / `release_reviewer`) with deterministic teardown via `runtime.close()` felt clean and production-ready.
2. **`@tool(min_scope="READ_ONLY", idempotent=True)` + `forced_tools`:** Combining least-privilege tool decorators with `forced_tools=["inspect_git_diff", "scan_hazard_patterns", "check_test_pairing"]` guaranteed 3/3 deterministic read-only tool calls with 0 tool errors before model synthesis — eliminating skipped-tool hallucinations on both OpenAI and Gemini.
3. **`Handoff` + `approval_callback` execution boundary:** The explicit `approval_callback(tool_name, args, approval_id)` gate intercepted `transfer_to_remediation_writer` before the target agent executed, allowing clean separation of operator `deny` and single-use `allow_once` approval tokens.
4. **`openminion doctor --check-turn`:** Running 27 checks including config hygiene, secret redaction (`No inline provider API secrets detected`), local-only gateway bind posture, storage migration readiness, and a live model smoke turn caught a missing `"default_channel": "console"` field in our custom config template immediately.

---

## Six Reproducible SDK Rough Edges & Actionable Suggestions

### 1. `Agent(output_type=BaseModel)` validates post-hoc without injecting the JSON schema into prompts or `response_format`
- **Observed in:** `openminion/api/agent.py` (`Agent._coerce_output`, lines 253–278)
- **What happened:** Passing `output_type=TriageReport` did not attach `TriageReport.model_json_schema()` to the system prompt or send `response_format` / `output_schema` to the provider. Both `gpt-4.1-mini` and `gemini-flash-lite-latest` returned prose or alternate field names (`file` instead of `file_path`), raising `AgentOutputValidationError`.
- **Workaround in PatchScout:** Explicitly specify the exact JSON keys and schema contract in `Agent(instructions=...)`, relying on `_extract_json_object()` to recover the JSON block.
- **Suggestion:** When `output_type` is a Pydantic `BaseModel`, automatically pass `output_schema` / `response_format` for providers declaring `supports_json=True`, or append a concise JSON-schema directive to the turn prompt by default.

### 2. Multi-turn calls on the same `session_id` fork a new thread unless `thread_id` is explicitly passed
- **Observed in:** `openminion/api/agent.py` (`Agent._build_payload`, lines 167–170) and runtime metadata (`thread_decision_action="fork_thread"`, `thread_decision_reason="settled_without_resume"`)
- **What happened:** Calling `agent.run(turn_1)` followed by `agent.run(turn_2)` on the same `Agent(..., session_id="...")` started a brand-new `brain_session` thread (`conv:<session>:<new_uuid>`) on turn 2 (`session_history_available="false"`), causing turn 2 to miss facts stored in turn 1 unless callers manually extracted `thread_id = turn_1.metadata["thread_id"]` and passed `thread_id=thread_id`.
- **Workaround in PatchScout:** Capture `thread_id = turn_1.metadata["thread_id"]` and pass `thread_id=thread_id` for same-thread continuity while omitting it on a distinct `session_id` for the isolated control check.
- **Suggestion:** Document `thread_id` propagation prominently in the Sessions SDK guide (or expose a `resume_last_thread=True` option on `Agent`), because developers reasonably expect consecutive `agent.run()` calls on a single `Agent(session_id=...)` instance to share conversational history by default.

### 3. Strict `task_entry` quote validation rejects valid model answers with an opaque clarify string
- **Observed in:** `openminion/modules/brain/loop/context/task_entry.py` (`apply_entry_task_context` lines 135–155 & `resolve_entry_task_update`)
- **What happened:** When the model emitted a `respond` tool call containing `task_update.set_conditions` whose `quote` field paraphrased rather than literally substring-matched the latest user message, `resolve_entry_task_update` raised `ValueError("A condition must quote the latest user input")`. The runtime caught `ValueError` and replaced the entire reply with:
  > `"openminion: I could not safely update the task conditions. Please restate the current task and its required conditions."`
  This happened frequently on lightweight models (`gemini-flash-lite-latest`, even when HTTP returned `200 OK` and `failed_llm_call_events=0`) and also on `gpt-4.1-mini` when prompts combined recall questions or long JSON schemas. When `output_type=BaseModel` was set, this plain-text clarify fallback caused a misleading `AgentOutputValidationError (json_invalid)`.
- **Suggestion:**
  1. When `task_update` validation fails on a read-only `respond` turn (no external side-effect tools), fall back to preserving the model's `answer` or auto-repairing `objective_kind="verbatim"` instead of discarding the response.
  2. Emit a typed warning/error code instead of returning a user-facing clarify string when `output_type` is active.

### 4. Stale Gemini preset default (`gemini-3.6-flash`) and 8× identical retries on HTTP `404 Not Found`
- **Observed in:** `openminion setup --list-providers` and HTTP retry loop during live Gemini testing
- **What happened:** The built-in Gemini setup preset recommends `gemini-3.6-flash`, which is not available on Google AI Studio. When configured with an unavailable or deprecated model ID (`gemini-3.6-flash`, `gemini-2.5-flash`, `gemini-2.0-flash`), the provider adapter retried the exact same `HTTP 404 Not Found` request **8 consecutive times** before failing.
- **Workaround in PatchScout:** Verified `gemini-flash-lite-latest` via direct model probing and shipped sanitized `examples/agents.gemini.json` and `examples/agents.openai.json` templates.
- **Suggestion:** Classify HTTP `404` (unknown/retired model ID) and `401`/`403` as non-retryable fail-fast errors, and keep preset default model IDs synced with live provider aliases.

### 5. Brain orchestrator amplifies per-turn LLM calls (3–7× RPM per `Agent.run()`)
- **Observed in:** `run_stats_json` and `llm_call_counts_by_purpose` (`entry`, `freshness_classify`, `reflect`, `act`)
- **What happened:** A single 3-tool discovery call in Stage 1 dispatched **7 underlying LLM API requests** (`18,629` input tokens on `gpt-4.1-mini`, `22,736` on Gemini), and even a simple no-tool turn dispatched **2–3 LLM calls**. On free-tier provider keys (~15 RPM), back-to-back stages rapidly trigger `HTTP 429 Too Many Requests`.
- **Workaround in PatchScout:** Added a `--pause-seconds` CLI flag and surfaced per-stage `llm_calls` / `tool_calls` telemetry in both `run-trace.json` and the web dashboard.
- **Suggestion:** Expose a lightweight `single_pass=True` or `brain_mode="direct"` option for deterministic pipeline stages (like pure JSON serialization or single-shot summarization) that do not need multi-step `freshness_classify` + `reflect` orchestration.

### 6. `provider_capability_matrix(catalog)` lacks a documented bridge from `APIRuntime` / `OpenMinionConfig`
- **Observed in:** `openminion/modules/llm/orchestration/capabilities.py` and `openminion/base/config/core.py`
- **What happened:** `OpenMinionConfig` exposes `.providers` and `.agents` rather than `.llm` or an `LLMCatalogConfig` instance, so calling `provider_capability_matrix(runtime.config.llm)` raises `AttributeError`.
- **Workaround in PatchScout:** Built `inspect_capabilities(runtime)` in `patchscout/workflow.py` to project `runtime.config.providers` (`openai`, `cortensor`, `ollama`) into `LLMCatalogConfig(profiles=[ProviderProfile(...)])` and call `provider_capability_matrix(catalog)`.
- **Suggestion:** Add a convenience helper `runtime.provider_capability_matrix()` directly on `APIRuntime` so apps can inspect active provider capabilities in one line.

---

## Cross-Provider Matrix Observed (`openminion==0.1.24`)

| Stage / Building Block | OpenAI (`gpt-4.1-mini`) | Gemini (`gemini-flash-lite-latest`) |
| --- | --- | --- |
| `openminion doctor --check-turn` | PASS (`24 ok / 3 warn / 0 fail`) | PASS (`24 ok / 3 warn / 0 fail`) |
| Stage 1: `@tool(READ_ONLY)` + `forced_tools` | PASS (`3/3` tools, `0` errors) | PASS (`3/3` tools, `0` errors) |
| Stage 2: `Agent(output_type=TriageReport)` | PASS (with explicit schema instructions) | Partial (requires explicit schema; occasionally hits `task_entry` fallback) |
| Stage 3: Shared `session_id` + `thread_id` vs Isolated | PASS (with `thread_id` propagation) | Blocked by `task_entry` `ValueError` clarify loop |
| Stage 4: `Handoff` + `approval_callback` (Deny + Allow-Once) | PASS (both gates invoked cleanly) | Blocked by `task_entry` before handoff tool call |
| Stage 5: `subagent()` bounded executive review | PASS | PASS |
