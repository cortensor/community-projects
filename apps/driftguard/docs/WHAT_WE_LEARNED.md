# What We Learned — Actionable Feedback for OpenMinion & Cortensor

Built on **OpenMinion `0.1.26`**, DriftGuard exercised the SDK end-to-end across offline deterministic tests, `APIRuntime` wiring tests, live cloud model runs (`free/claude-sonnet-4.6`), and live dogfooding against `openminion/openminion` itself. Below are concrete, reproducible findings and product suggestions.

---

## 1. `output_type` Coercion Runs Before `policy_confirmation_prompt` Inspection
- **Where:** `openminion/api/agent.py` (`Agent._to_run_result`, line `409`).
- **Observed Behavior:** When an `Agent` configured with `output_type=SomePydanticModel` triggers a policy pause (`respond_kind == "policy_confirmation_prompt"` — for instance when an LLM spontaneously calls built-in `task.update`), `_to_run_result()` immediately calls `self._coerce_output(reply_text)` on the human confirmation prompt text (`"drift_coordinator: Policy confirmation required..."`). That raises `AgentOutputValidationError` and discards `thread_id` and `metadata["respond_kind"]`, making typed-output + interactive confirmation mutually exclusive on tool turns.
- **Suggested Fix:** Skip `_coerce_output` when `metadata_value.get("respond_kind") == "policy_confirmation_prompt"` (or allow `output` to remain `None` on paused/error turns so callers can safely resume via `agent.run("yes", thread_id=result.thread_id)`).

## 2. `AgentProfileConfig.name` vs. Profile Dict Key (`UnknownProfileError`)
- **Where:** `openminion/base/config/core.py` (`resolve_default_agent_id`, line `355` & `resolve_agent_config`, line `407`) called via `openminion/services/runtime/ingress/timeout.py` (`_minimum_api_turn_timeout_for_provider`).
- **Observed Behavior:**
  1. When `agents.json` defines more than one agent profile (e.g., `drift_coordinator` and `patch_drafter`), `APIRuntime.from_config_path()` raises `UnknownProfileError` if `default_agent` is blank, even when the caller explicitly passes `agent_id="drift_coordinator"` to `Agent(...)`.
  2. If `AgentProfileConfig.name` contains a human-readable display string (`"DriftGuard Coordinator"`) that differs from its dict key (`"drift_coordinator"`), `resolve_timeout_seconds()` passes the display string back into `resolve_agent_config()` and crashes with `UnknownProfileError: Unknown agent profile 'DriftGuard Coordinator'`.
- **Suggested Fix:** Always key `resolve_agent_config()` by the canonical `agent_id` key rather than the display `name`, and honor an explicit `Agent(agent_id=...)` without requiring `default_agent` when constructing single-agent runtime handles.

## 3. Adaptive `run_state == "completed"` When Closure Judgment Fails
- **Where:** `openminion/modules/brain/loop/adaptive/finalization.py` (`_closure_unverified_result`, line `152`).
- **Observed Behavior:** During `live-demo-final --resume`, OpenMinion emitted `"[act] closure judgment unavailable; turn marked unverified and stopped..."` in `result.text`, yet returned `result.run_state == "completed"` and `metadata["finish_reason"]` without surfacing an explicit exception or `"unverified"` `run_state` field on `AgentRunResult`.
- **Suggested Fix:** Expose a distinct `run_state` (e.g., `"unverified"` or `"stopped_closure"`) or surface structured `closure_reason_code` directly in `AgentRunResult.metadata` / `AgentRunResult.run_state` so SDK applications can programmatically detect unverified closures without string-matching `result.text`.

## 4. `task_entry` Condition Splitting on CLI Arguments in User Prompts
- **Where:** `openminion/modules/brain/loop/context/task_entry.py` (line `173`).
- **Observed Behavior:** Including double-quoted CLI examples (e.g., `--instruction "New instruction"`) inside an audit prompt occasionally caused OpenMinion's entry classifier to interpret the audit summary as a task-condition mutation, returning `"I could not safely update the task conditions. Please restate..."` instead of calling the forced `scan_markdown_claims` tool.
- **Suggested Fix:** Provide a per-`Agent` option to disable built-in task-scheduler mutation tools (`task.update` / `tool.request`) when callers intentionally supply a bounded `tools=[...]` allowlist.

## 5. Multi-Phase Token Overhead & Timeout Alignment
- **Observed Behavior:** A single `forced_tools=["scan_markdown_claims"]` turn consumed `5–8` internal LLM calls (`18,035–24,179` input tokens, `35–85s` wall time) across internal `DECIDE`, `ACT`, `freshness_classify`, `judge`, and `reflect` passes. Notice `gateway.api_turn_timeout_seconds` defaults to `45s`, which is lower than `providers.ollama.timeout_seconds` (`60s`) and easily tripped on tool-using turns unless `timeout_seconds` is explicitly overridden.
- **Suggested Fix:** Automatically raise `gateway.api_turn_timeout_seconds` to at least the selected provider's configured timeout (as already done selectively for `cortensor` in `timeout.py:60`), and document a lightweight fast-path mode for single-tool SDK agents.

## 6. Native Gemini Profile Gap & Primitive Tool Schemas (`#1116`)
- `OpenMinionConfig.providers` in `0.1.26` already ships first-class `CortensorProviderConfig` (with `session_id`, `precommit_timeout_seconds`, and `privacy_level`) alongside `openai`, `anthropic`, `openrouter`, `cerebras`, `groq`, and `ollama` — making Cortensor Portal integration clean. However, there is no first-class `gemini` provider entry yet; we configured Gemini via `OpenAIProviderConfig` overriding `base_url` to Google's OpenAI-compatible endpoint.
- Keeping all DriftGuard `@tool` inputs as flat `str`/`int`/`bool` parameters completely avoided `#1116` (`Optional[list[str]]` stringified JSON validation failures, captured in `tests/tools/test_openminion_1116_repro.py`).

## 7. Real Repo Findings & Tooling Takeaways From Auditing `openminion/openminion`
- **Multi-level CLI parsing (`1 -> 2 -> 3` subcommands):** Real-world CLIs like `openminion tasks scheduler status --json` use 3-level subcommand trees. Our first pass checked only 1-level `--help` and flagged 10 false positives; upgrading DriftGuard to probe `3 -> 2 -> 1` `--help` subcommand prefixes eliminated every CLI false positive across `138` scanned claims.
- **Cold-start subprocess imports on Windows:** `python -m openminion ... --help` against an uncompiled `src/` checkout takes ~3–5 seconds cold on Windows, so our `--help` timeout was raised from `5s` to `15s` with per-subcommand caching.
- **Confirmed Doc Drift:** Even with conservative rules, DriftGuard verified a stale tracker path in `docs/guides/commerce-order-care.md:95` (`docs/trackers/wip/openminion-commerce-order-lifecycle-readiness-2026-10-06-tracker.md` missing from the repo) and detected `docs/source-tree-owner-map.md:10` referencing `src/openminion/README.md` (explanatory prose contrast).
