# What We Learned (Actionable OpenMinion & Cortensor Feedback)

These notes come directly from building and running `cortensor-bridge` on `openminion==0.1.25` (and verifying against `dev` `e2689d8`) across Windows Python `3.15.2`, a deterministic HTTP fault simulator, and live Gemini, Gemma 4, and Groq endpoints.

## 1. Fix `APIRuntime.submit_turn()` Parity with `Agent` and `run_turn()`

- **Optional `session_id` and `target` forwarding ([openminion#1009](https://github.com/openminion/openminion/issues/1009)):** `docs/building-agentic-applications.md` documents `submit_turn()` as the primary application runtime API with an optional `session_id`, yet `build_manager_turn_request()` throws `ValueError` when `session_id` is omitted and `_lift_payload_fields()` drops `target` to `"api-user"`.
- **Silent Turn 2+ replay when `deliver=False` ([openminion#1012](https://github.com/openminion/openminion/issues/1012)):** Every caller following the documented `submit_turn(payload={"session_id": ..., "deliver": False})` pattern silently gets Turn 1's cached `final_text` on Turn 2, Turn 3, and beyond unless it sets the internal metadata flag `caller_handles_delivery="true"`. Because `tests/api/test_agent_sessions.py` only tested idempotency replay and conflict after Turn 1, this regression stayed hidden. `submit_turn_payload()` should mark caller-handled delivery automatically when `deliver=False`.

## 2. Harden `CortensorProvider` Envelope Handling and Token Budgets ([openminion#1010](https://github.com/openminion/openminion/issues/1010))

- `_post_with_retries()` checks `_extract_error_message()` before verifying whether `choices` already contains a valid response, and `_extract_error_message()` treats any top-level `"message"` string as a fatal `PROVIDER_ERROR`. Gateways returning `{"status": "ok", "message": "completed", "choices": [...]}` fail despite HTTP 200 and valid choices.
- `_resolve_max_tokens()` applies a hard `4096` floor even when a caller explicitly sets `max_output_tokens=256`. Reserve the `4096` floor for unset defaults so bounded probes and health checks do not request 4k output tokens unnecessarily.

## 3. Respect `home_root` in Local Manifest Plugin Discovery ([openminion#1011](https://github.com/openminion/openminion/issues/1011))

- `_build_default_plugin_registry()` calls `resolve_services_plugin_paths(None)` without passing `home_root` or `runtime_env`, causing `APIRuntime.from_config_path(..., home_root=...)` to fall back to `Path.cwd()` when `OPENMINION_PLUGIN_PATHS` is unset.
- Two smaller authoring rough edges we hit while writing `plugins/cortensor_bridge/cortensor_bridge.py`:
  - `requested_capabilities` on a `local-dev` manifest triggers an opaque `"Plugin activation failed."` error (`approval_required_high_risk`) without naming which capability caused it.
  - Dynamically loaded plugin modules fail Pydantic `model_validate()` on `Literal[...]` fields if `from __future__ import annotations` is present unless the author calls `model_rebuild()` manually.

## 4. Token Footprint and Reasoning-Model Headroom (Gemma 4 & Groq Free Tier)

- A single OpenMinion `submit_turn` tool call sends 3 to 6 sequential LLM calls (planning, tool call, closure judge, finalization) totaling **9,400 to 17,800 input tokens** per user request. On Groq's free tier (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`), that footprint frequently trips TPM/OTPM rate limits (`429`) on back-to-back turns.
- **Gemma 4 (`gemma-4-26b-a4b-it`):** Gemma 4 emits `<thought>...</thought>` blocks before its answer. Under OpenMinion's default `60s` timeout and tight `max_tokens` budgets, Gemma 4 either times out or runs out of output tokens inside `<thought>`. Setting `timeout_seconds >= 90` and stripping `<thought>...</thought>` before JSON parsing made Gemma 4 tool calling (`audit_posture`) and JSON consistency checks work cleanly when the endpoint did not return `503`.

## 5. Multi-Turn `task_context` Preflight Collisions and Prompt Leaks

- Running a second distinct tool-requiring `submit_turn` on a `session_id` that already completed a prior tool turn frequently triggers `"I could not safely update the task conditions"` (`#870` / `#895`), and follow-up non-tool turns can surface raw `respond(answer=..., freshness="local_only")` syntax to the user. Scoping each approval-gated cutover action to its own `session_id` (while linking them under one application `CutoverLedger`) keeps workflows reliable today.
- Note also that `openminion.modules.llm.providers` converts dots to underscores in OpenAI tool definitions (`plugin.cortensor_bridge.write_cutover_profile` becomes `plugin_cortensor_bridge_write_cutover_profile` on the wire), which builders writing custom simulators or eval harnesses should handle explicitly.
