# What We Learned Building `minion-guard` on OpenMinion `0.1.26`

## 1. Original SDK Bug Found, Reproduced Offline, & Reported Upstream
- **Upstream Issue Filed:** [`openminion/openminion#1147`](https://github.com/openminion/openminion/issues/1147)
- **Local Reproduction & Patch:** [`probes/run_sdk_probes.py`](probes/run_sdk_probes.py), [`probes/probe_results.json`](probes/probe_results.json), and [`probes/proposed-fix.patch`](probes/proposed-fix.patch)
- **Root Cause:** In `openminion==0.1.26`, `openminion/modules/brain/loop/tools/runtime.py:360-366` implements `_normalize_finalization_status_response()` using only `_normalize_signal_response()` (which looks for `<finalization_status>{...}</finalization_status>` text trailers). Unlike `_normalize_submit_output_final_answer_response()` directly below it (`runtime.py:378-427`), it ignores native `ToolCall(name="finalization_status", arguments={...})` responses. When `pending_finalization_active` asks the model for the `finalization_status` signal (`postprocess/engine.py:82`), native tool-calling models invoke `finalization_status` as a tool call, leaving it in `response.tool_calls` and causing `AdaptiveLoopRunnerPostprocessMixin._validate_tool_calls()` (`postprocess/engine.py:703-752`) to abort the turn with `ADAPTIVE_TERM_DISALLOWED_TOOL`:
  ```text
  act_loop_adaptive does not expose tool 'finalization_status' in the current loop. Activate it before use.
  ```
- Per OpenMinion's contribution workflow, we filed the minimal zero-network repro in `#1147` and are waiting for maintainer scope confirmation before opening an upstream fix PR.

## 2. Existing OpenMinion `0.1.26` Friction Observed & Navigated
1. **Entry `task_update` preflight strictness (`#719`, `#870`, `#927`):**
   OpenMinion's entry loop attaches `with_task_update_schema` (`task_entry.py:308-323`) requiring an exact verbatim `user_quote` and zero extra `question_quote` unless clarifying. Multi-line prompts or ambiguous path wording triggered `invalid_task_context_update` (`"I could not safely update the task conditions..."`) with zero tools executed.
   - **Builder Mitigation in `minion-guard`:** Kept Turn 1 prompts short and single-line with zero quotes (`"Audit the target workspace root and write the audit report."`), enforced sequential one-tool-per-step instructions, added a bounded cold-start retry if Turn 1 hits `invalid_task_context_update` with `tool_calls == 0`, and framed Turn 2 `resume=True` follow-ups explicitly as plain Markdown responses without tool calls (hitting the text fast-path at `task_entry.py:116-124`). Verified end-to-end in `verify-approval`: `denied_run` hit `-r1`, executed 4 tool calls, and cleanly blocked `write_audit_report` (`denied_count: 1`, `report_written: false`), while `approved_run` executed 4 tool calls, approved `write_audit_report` (`approved_count: 1`, `report_written: true`), and completed Turn 2 (`resume=True`).
2. **Non-retryable HTTP `404` retry loop (`#1019`):**
   Reproduced deterministically via [`probes/run_sdk_probes.py`](probes/run_sdk_probes.py) (not re-filed since `#1019` already tracks it): `flow._call_with_retries()` executed 3 attempts on `PROVIDER_ERROR` with `status_code=404, retryable=False`.
3. **`APIRuntime` lifecycle (`#1134`):**
   `APIRuntime.from_config(...)` returns an object with `.close()` but no `__enter__`/`__exit__`, requiring explicit `try ... finally: runtime.close()` blocks around diagnostics and audits.
4. **Windows pytest temp permissions:**
   On Windows environments with restrictive `%LOCALAPPDATA%\Temp` ACLs, passing `--basetemp=.pytest_tmp` avoids `[WinError 5]` teardown errors when exercising isolated temp workspaces.
