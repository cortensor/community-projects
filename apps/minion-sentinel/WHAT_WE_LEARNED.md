# What We Learned & Actionable Feedback

Building and live-testing `minion-sentinel` against **`openminion==0.1.26`** (source checkout on Windows 11, Python 3.12.6, with live Gemini `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, and `gemini-3.6-flash`) surfaced several high-value strengths and reproducible bugs.

## What Worked Well

1. **Public SDK surface (`openminion` & `openminion.api`):** `Agent`, `subagent`, `@tool`, `MemoryBundle`, and `APIRuntime.submit_turn()` compose cleanly without merging application state into OpenMinion's SQLite database.
2. **Fail-closed Policy & Subagent Isolation:** `PolicyCtl` consistently gated `write_audit_report` (`REQUIRE_CONFIRM`), blocking writes on `--approval deny` and executing cleanly on `--approval allow_once`. `subagent(...)` strictly enforced isolated context and excluded write tools.
3. **Rich Internal Telemetry (`OPENMINION_TRACE_REQUESTS=1` + `telemetry.db`):** Exact HTTP request/response/structured traces made root-causing live LLM and closure-gate failures straightforward.
4. **Built-in Cortensor Presets:** `cortensor-portal` and `cortensor-router` are pre-wired in `openminion setup --list-providers --json`.

---

## Reproducible Bugs & Rough Edges (With Root Cause Evidence)

### Bug 1 (High Impact — Maintainer Confirmed): `bridge._decode_bridge_json_like()` double-parses `ClosureJudgment.final_answer` from `str` to `dict`, breaking `Agent(output_type=...)`
- **Reported Upstream:** [openminion/openminion#1087](https://github.com/openminion/openminion/issues/1087) *(confirmed by maintainer `@wireindevice` at `bridge.py` normalization owner; kept proposal-only under standing provider/brain/core hold)*
- **Affected Version:** `openminion==0.1.26` (`src/openminion/modules/llm/providers/bridge.py`, lines 68–109)
- **Steps to Reproduce:**
  1. Run an `Agent(output_type=MyPydanticModel, instructions="Return only raw JSON...")` against an OpenAI-compatible provider (e.g., `gemini-3.1-flash-lite`).
  2. Enable `OPENMINION_TRACE_REQUESTS=1` and observe the `judge` step (`ClosureJudgment`).
- **Expected Behavior:** The provider's `submit_output` argument `"final_answer": "{\"repo_name\": ...}"` remains a JSON `str` and validates against `ClosureJudgment.final_answer: str | None`.
- **Actual Behavior:** `_decode_bridge_json_like()` recursively `json.loads()` every `str` value starting with `{` or `[` inside `arguments`. It mutates `final_answer` from `str` into `dict`, failing Pydantic validation (`Input should be a valid string` at `path: final_answer`). After retries exhaust, `finalization.py:_closure_unverified_result()` returns an error string (`"openminion:  closure judgment unavailable; turn marked unverified and stopped..."`) as `raw["body"]` with `error_code=null` instead of raising `ProviderError`/failing cleanly.
- **Proposed Fix:** Only decode outer JSON wrapper keys (`decision`, `output`, `result`, `payload`) when appropriate, and **never** recursively `json.loads()` arbitrary string fields inside `submit_output` or tool arguments. Also fix the double space after `openminion:` in `_closure_unverified_result()` (`finalization.py:153`).

### Bug 2: `APIRuntime.submit_turn()` without `caller_handles_delivery` poisons subsequent `Agent.run()` calls on the same `session_id`
- **Affected Version:** `openminion==0.1.26`
- **Steps to Reproduce:**
  1. Call `runtime.submit_turn(payload={"message": "Summarize...", "session_id": "s1", "deliver": False})` without `"inbound_metadata": {"caller_handles_delivery": "true"}`.
  2. Follow up with `Agent(runtime=runtime, session_id="s1").run("Write file...")`.
- **Expected Behavior:** The second turn executes normally.
- **Actual Behavior:** `openminion.db` retains `undelivered_response_pending`, so `gateway_routing` replays the `submit_turn()` summary in ~259ms (`provider_calls_total: 0`, `thread_decision_action: "replay"`) and skips the second agent turn completely.
- **Recommendation:** Treat `deliver=False` in `APIRuntime.submit_turn()` identically to `caller_handles_delivery="true"` in `Agent._build_payload()`.

### Finding 3: `openminion doctor --json` emits non-JSON `stderr` on missing config (and 80 bootstrap `INFO` lines on `stderr`)
- **Reported Upstream:** [openminion/openminion#1088](https://github.com/openminion/openminion/issues/1088)
- **Verified Behavior (separated `stdout`/`stderr` on Windows 11, `0.1.26`):**
  - **Missing config:** `openminion --config missing.json doctor --json` exits `2` with empty `stdout` and plain-text `openminion: config file not found: ...` on `stderr` (fails in `ConfigManager` before `doctor` runs).
  - **Valid config:** `doctor --json` exits `0` with valid parseable JSON on `stdout` (`273,542` bytes) and `80` bootstrap `INFO` lines on `stderr` (our initial shell runner merged `stdout`+`stderr`; separated capture confirms `stdout` itself stays valid JSON).

### Finding 4: `openminion skill test` flattens H2 sections after YAML frontmatter + H1
- **Steps to Reproduce:** Put YAML frontmatter, `# Title`, `## Goal`, `## Procedure` in `SKILL.md` and run `openminion skill test`.
- **Actual:** Emits `parse.warning:h2_flattened_into_parent:goal` and `"missing purpose/goal section"` even though `## Goal` and `## Procedure` exist.

### Finding 5: `task_update` quote provenance rejects JSON-containing user inputs on lighter models
- **Observation:** Including raw JSON snippets (quotes/brackets) or Windows backslashes in `user_input` causes lighter models (`gemini-3.5-flash-lite`) to fail `user_quote in user_input` inside `resolve_entry_task_update`, returning `"I could not safely update the task conditions."` Keeping `user_input` concise plain prose and moving structured context to `instructions` avoids this cleanly.

### Finding 6: `APIRuntime.submit_turn()` reports `TurnResponse.telemetry.tokens_in/out == 0`
- On live Gemini runs, `APIRuntime.submit_turn()` returned `TurnResponse.telemetry.tokens_in == 0` and `tokens_out == 0` (while `duration_ms` was populated), even though `telemetry.db` recorded real `provider_input_tokens` and `provider_output_tokens` for the same turn.
