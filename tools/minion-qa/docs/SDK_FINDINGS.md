# OpenMinion 0.1.26 SDK Findings & Field Notes

These findings were observed and verified directly while building **MinionQA** against `openminion==0.1.26` with live OpenAI-compatible inference and OpenMinion's internal `entry -> act -> freshness_classify -> judge -> reflect` pipeline.

## 1. `override_system_prompt` + Raw-JSON Constraints Break `closure_gate` (`judge`)
- **Symptom:** Passing `Agent(instructions="... Return ONLY a single raw JSON object ...", output_type=QAReport)` causes OpenMinion's closure judge to fail with:
  `[act] closure judgment unavailable; turn marked unverified and stopped.`
  Telemetry logs `brain.closure_gate.invalid_structured_output` and `brain.fail_closed.judge_invalid_output`.
- **Root Cause:** Replacing the system prompt (`payload["override_system_prompt"]`) and forcing raw JSON without a concise natural-language summary disrupts the closure judge's structured evaluation, and oversized tool payloads (>1,200 tokens) push `mission_snapshot` over the judge context pack cap (`total_cap_tokens=1200`), dropping `toolsum` evidence segments.
- **Workaround in MinionQA:** Keep `qa_collect_evidence` compact (`report_draft` + `observed_at`) and ask for a concise 1-sentence summary followed by the `QAReport` JSON object; `Agent._coerce_output` recovers the balanced JSON object automatically via `_extract_json_object`.

## 2. Freshness Verifier Requires Explicit `observed_at` in Tool Outputs
- **Symptom:** Tool outputs lacking an ISO timestamp trigger freshness classification ambiguity or extra verification turns.
- **Fix:** Every MinionQA `@tool` stamps `observed_at` (UTC ISO-8601) onto its returned dictionary.

## 3. `APIRuntime.tools` Registration Lock Deadlock Under `submit_turn()`
- **Symptom:** Holding `runtime.tools.temporary_registration_scope()` across `runtime.submit_turn()` + `handle.stream()` blocks the background turn worker when it reads `runtime.tools`, leaving the run stuck in `run.queued`.
- **Fix:** Register user `@tool` families with `openminion.modules.tool.framework.build_registrar(family).register(runtime.tools)` and set `prompt_visible_runtime_name = True`, then clean up in `finally`—without holding `temporary_registration_scope()` across `handle.stream()`.

## 4. `handle.stream()` Approval Phase Filtering
- **Symptom:** `handle.stream()` emits multiple `chunk.kind == "approval"` chunks (including resolution lifecycle updates).
- **Fix:** Filter specifically on `chunk.kind == "approval" and chunk.data.get("phase") == "requested"` before invoking `handle.resolve_approval(approval_id=..., decision=...)`.

## 5. `min_scope="POWER_USER"` vs Default `WRITE_SAFE` Approval Gate
- **Symptom:** A `@tool(min_scope="POWER_USER", idempotent=True)` triggers `approval`, yet even after `decision="allow_once"` OpenMinion rejects execution with `required tool.execute.elevated scope, which was denied`.
- **Fix:** Use `@tool(idempotent=True)` (default `WRITE_SAFE`) or `@tool(dangerous=True)` for tools intended to execute after interactive `allow_once` approval.

## 6. Router Prompt Sensitivity (`"updating ..."`)
- **Symptom:** User prompts containing phrases like `"updating report_draft"` can trigger OpenMinion's `entry` router false positive: `I could not safely update the task conditions. Please restate the current task and its required conditions.`
- **Fix:** Phrase post-tool aggregation neutrally (`"incorporate the test pass/fail results into the QAReport JSON object"`).

## 7. Structured Fallback Parser Mode Leaks Tool-Call Envelopes
- **Observation:** In `openminion/modules/llm/providers/tool_calls/fallback.py`, `fallback_parser_policy='structured'` / `allow_explicit_tool_envelopes=False` can emit raw `{"type":"function",...}` or `{"tool_calls":[...]}` JSON strings as assistant text on open-weights models.
- **Workaround in MinionQA:** `_extract_report_from_text()` unwraps `respond` tool-call envelopes automatically when recovering `QAReport`.
