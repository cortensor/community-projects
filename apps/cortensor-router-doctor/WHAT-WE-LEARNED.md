# What We Learned — Actionable Feedback for OpenMinion & Cortensor

Building `cortensor-router-doctor` end-to-end on `openminion==0.1.24` with a real local 3B model (`Ollama` + `qwen2.5:3b` on Windows 11) highlighted both what makes OpenMinion genuinely compelling and the five highest-leverage fixes that would immediately improve developer onboarding for Cortensor builders.

## What Already Shines in OpenMinion `0.1.24`
1. **Safety-first tool scoping (`@tool(min_scope="READ_ONLY")` + `approval_callback`):** Having read-only inspection tools run frictionlessly while write tools and `Handoff`s deterministically pause for an operator decision is a real production differentiator. Even when our local 3B model tried to call `write_remediation_runbook` twice, OpenMinion's policy gate + our single-use callback blocked the second write before touching disk.
2. **First-class Cortensor provider config:** `agents.json` already ships rich Cortensor-specific knobs (`precommit_timeout_seconds`, `transport_timeout_buffer_seconds`, `result_wait_attempts`, `session_pool`, `dedicated_session_ids`, `privacy_level`), which enabled our agent to audit real decentralized inference failure modes without custom config boilerplate.
3. **Provider-neutral Python SDK:** Switching between local `ollama`, `cortensor-portal`, and `cortensor-router` requires zero application code changes—only `--agent` or `agents.json`.

## Top 5 Actionable Product Recommendations

### 1. Default Ollama `tool_call_strategy` to `"hybrid"` or `"native"` (not `"fallback"`)
- **Problem:** `openminion setup --provider ollama` writes `"tool_call_strategy": "fallback"`. On tool-capable Ollama models (`qwen2.5`, `llama3.1`, `mistral`), `"fallback"` caused `forced_tools` to be silently bypassed and the model hallucinated tool execution (`"The runbook has been written..."` while `runbook_exists=False`).
- **Recommendation:** Default Ollama's `tool_call_strategy` to `"hybrid"` (try native `/api/chat` `tools`, fall back only if Ollama returns a model-unsupported-tools error) and surface a clear warning if `forced_tools` completed with 0 actual tool invocations.

### 2. Automatically inject `output_type.model_json_schema()` into model requests
- **Problem:** In `src/openminion/api/agent.py`, `Agent(output_type=BaseModel)` validates replies *after* inference (`model_validate_json`) without sending the JSON schema to Ollama (`format` field) or appending schema instructions to the system prompt. Small models consistently invent their own keys until the developer duplicates the entire schema in the prompt.
- **Recommendation:** When `output_type` is a Pydantic `BaseModel`, pass `model_json_schema()` to provider native structured-output parameters (`response_format` / Ollama `format`) and/or automatically append a compact schema contract to the turn prompt.

### 3. Don't leak internal `act_loop_adaptive` errors as `result.text` when `tools=None`
- **Problem:** With `tool_call_strategy: "native"` and `tools=None`, a conversational turn caused `qwen2.5:3b` to emit a hallucinated built-in tool call (`review.diff`), and OpenMinion returned the raw internal message `act_loop_adaptive does not expose tool 'review.diff' in the current loop. Activate it before use.` as the final `result.text` (exit code 0).
- **Recommendation:** When an `Agent` has no tools attached (`tools=None` and no built-in tools activated), omit the `tools` array from the provider call entirely; if a model still attempts an unavailable tool, recover via one plain-text retry rather than surfacing internal loop diagnostics to end users.

### 4. Make `openminion doctor --json` compact and Windows-NTFS-aware
- **Problem:** On Windows 11, `openminion doctor --check-turn --json` emits **275 KB** of JSON on stdout plus **20.8 KB** of `INFO` bootstrap logs on stderr, and flags fresh `.openminion\memory` directories as `world-writable` with Unix `chmod 750` remediation text because `os.stat().st_mode` always returns `0o777` on Windows NTFS.
- **Recommendation:** Check `os.name == "nt"` before running POSIX `stat` mode bit checks (or inspect Windows ACLs / emit `INFO` instead of `WARN`), keep `--json` concise by default (with `--verbose` for full component dumps), and silence `INFO` bootstrap logs when `--json` is passed.

### 5. Strip `<agent_id>: ` prefix from SDK `AgentRunResult.text`
- **Problem:** Programmatic SDK calls return `result.text` prefixed with `"openminion: "` (console channel formatting), forcing downstream Python callers to strip the prefix before parsing Markdown or JSON.
- **Recommendation:** Keep channel prefixes in the console renderer only, and return clean model text in `AgentRunResult.text` and `TurnResponse.final_text`.
