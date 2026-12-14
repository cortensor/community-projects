# What We Learned & Actionable Feedback for OpenMinion / Cortensor

Running `openminion==0.1.26` end-to-end against a real local model (`Ollama qwen2.5:3b`) surfaced five concrete improvements that would noticeably help builders deploying local or Cortensor-backed agents:

1. **Strip Channel Prefixes Before `Agent(output_type=...)` JSON Coercion**
   - **Observed:** `Agent._coerce_output()` in `openminion/api/agent.py:287` calls `self.output_type.model_validate_json(text)` on the raw console-formatted string (which starts with `"openminion: ..."`), causing immediate `AgentOutputValidationError` even when structured output is attempted.
   - **Suggestion:** Strip the channel/agent display prefix (or extract the raw assistant body from `raw["body"]` before display formatting) prior to Pydantic validation.

2. **Avoid Mixing `task_update` Metadata Into User `@tool` Arguments**
   - **Observed:** In our logged `radar-final-01` run, `scan_repository_layout` received unexpected keys (`operation: "resume"`, `expected_revision: 1..5`, `user_quote`, `objective`) in `tool_args`. Strict Python functions without `**kwargs` or strict Pydantic validation risk failing on unexpected keys.
   - **Suggestion:** Filter tool call arguments against the declared `@tool` parameter schema before invoking user tool callables.

3. **Respect `@tool(idempotent=True)` or Add `read_only=True` in Action Policy**
   - **Observed:** Safe, read-only scanners decorated with `@tool(idempotent=True)` defaulted to `Risk: write` (`ENFORCE_SAFE_CONFIRM`), blocking headless Python scripts unless `approval_callback` was wired.
   - **Suggestion:** Allow `@tool(..., read_only=True)` (matching `action_policy.allow_read_only_without_prompt: true`) so pure inspection tools run smoothly out of the box.

4. **Make `openminion config init --provider ollama` Default to `"native"` Tool Calling (or Auto-Detect)**
   - **Observed:** With the default `tool_call_strategy: "fallback"` and `schema_exposure: "stub_first"`, `qwen2.5:3b` responded in plain text (`tool_calls: 0`). Switching to `native` + `full` immediately unlocked real tool calls.
   - **Suggestion:** Modern Ollama models (`qwen2.5`, `llama3.1+`) support native `/api/chat` tool schemas; defaulting or prompting for `native` improves first-run success for new builders.

5. **Make `openminion verify` Package-Aware in `pip` Installs**
   - **Observed:** Running `openminion verify` inside a virtual environment failed with `tests directory not found: .venv\Lib\tests` because unit tests aren't shipped inside the wheel.
   - **Suggestion:** Skip or cleanly report `unit (source checkout only)` when installed from PyPI so `verify` accurately validates runtime health for SDK users.
