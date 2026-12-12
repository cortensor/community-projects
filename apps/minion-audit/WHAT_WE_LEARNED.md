# What We Learned — Actionable Product Feedback for OpenMinion & Cortensor

Building `MinionAudit` on `openminion==0.1.26` gave us hands-on insight into what already feels solid and where small, high-leverage improvements will save the next wave of Cortensor Hackathon and Mainnet Full Alpha builders hours of debugging.

## What Worked Particularly Well

1. **Risk-scoped `@tool` + `approval_callback` is a standout primitive.** Separating `READ_ONLY` evidence tools from `WRITE_SAFE` side-effecting tools lets builders keep read paths fast and frictionless while gating writes with a deterministic operator callback—no custom wrapper framework needed.
2. **Provider-neutral `APIRuntime` + `agents.json` switching.** Once the config structure is right, switching the exact same Python agent from `echo` (CI/offline tests) to `openrouter`, `gemini` / Gemma 4, `cortensor-portal`, or `cortensor-router` requires zero code changes.
3. **Rich execution receipts on `AgentRunResult.metadata`.** Having `tool_execution_count`, `tool_verified`, `tool_results`, `run_id`, `thread_id`, and token counters available after every turn makes evidence-gated agents auditable and debuggable.

## Top Actionable Improvements

### 1. Harden `Handoff` string normalization (`src/openminion/api/handoff.py`)
- **Problem:** Whitespace-only `target.instructions` (`"   \n  "`) triggers an unhandled `IndexError` in `Handoff.resolved_description()`, and whitespace-only `Handoff(name="   ")` / `Handoff(description="   ")` returns empty strings instead of falling back.
- **Suggested fix:** Strip overrides first before truthiness checks, and check the stripped string before `.splitlines()[0]`. Verified patch: [`patches/0001-fix-handoff-whitespace-resolution.patch`](patches/0001-fix-handoff-whitespace-resolution.patch).

### 2. Scan all JSON object spans in `Agent._coerce_output()` (`src/openminion/api/agent.py`)
- **Problem:** Models often summarize tool output or include a small JSON example (`{"status": "ok"}`) before emitting the final structured verdict JSON. Because `_extract_json_object()` returns only the *first* `{...}` span, `_coerce_output()` raises `AgentOutputValidationError` even when the valid Pydantic JSON appears later in the same reply.
- **Suggested fix:** Iterate all top-level decodable JSON object spans (`_iter_json_objects`) and validate each candidate before failing. Verified patch: [`patches/0002-fix-agent-json-object-recovery.patch`](patches/0002-fix-agent-json-object-recovery.patch).

### 3. Guard `CortensorProvider` retry/backoff bounds (`src/openminion/modules/llm/providers/cortensor/adapter.py`)
- **Problem:** Setting `empty_result_max_attempts: 0` skips the `while` loop and crashes with a raw `AssertionError` on `assert parsed is not None`; negative `empty_result_backoff_ms` crashes `random.randint(0, int(backoff * 0.3))` with `ValueError`.
- **Suggested fix:** Clamp `empty_result_max_attempts = max(1, ...)` and `empty_result_backoff_ms = max(0, ...)`. Verified patch: [`patches/0003-fix-cortensor-empty-attempts-guard.patch`](patches/0003-fix-cortensor-empty-attempts-guard.patch).

### 4. Bridge the gap between `openminion setup --list-providers` IDs and `agents.json` runtime adapter IDs
- **Problem:** `openminion setup --list-providers` advertises `cortensor-portal` and `gemini`, so builders who hand-author `agents.json` naturally write `"provider": "cortensor-portal"` or `"provider": "gemini"`. `APIRuntime.from_config_path()` then fails with `ProviderError: Unknown provider 'cortensor-portal'. Supported: anthropic, cerebras, claude, cortensor, echo, groq, ollama, openai, openrouter`.
- **Suggested fix:** Either resolve setup-preset aliases cleanly in the factory with a helpful warning, or include the exact runtime-provider mapping in the `ProviderError` hint (e.g., *"Use provider='openai' with base_url='https://api.cortensor.app/v1' for cortensor-portal"*).

### 5. Surface upstream HTTP error bodies in `ProviderError`
- **Problem:** During live provider testing, OpenMinion reported `openai request failed with HTTP 404: HTTP 404` and `HTTP 402: HTTP 402` without the upstream JSON error message (e.g., unknown model ID vs. insufficient credits vs. trailing-slash path mismatch).
- **Suggested fix:** Include a sanitized, truncated snippet (first 200 chars, secrets stripped) of the upstream error message in `ProviderError` so builders can immediately distinguish a bad model name from a billing/quota error.

### 6. Avoid writing machine-local absolute paths into `storage.path` by default
- **Problem:** `openminion --config agents.json setup ...` writes the host's absolute temp/home path into `storage.path` (e.g., `C:\Users\<user>\...`). Builders who copy or commit that config accidentally leak local usernames and break teammates' runs.
- **Suggested fix:** Default project-scoped configs to a relative path such as `.openminion/state/openminion.db` (resolved relative to `OPENMINION_DATA_ROOT` or config parent).

### 7. Optional minimal tool bootstrap for SDK-only apps
- **Problem:** Every `APIRuntime.from_config_path()` call imports and registers all 106 built-in tools (Kubernetes, IaC, Playwright, Weather, GWS, etc.), adding several seconds of cold-start latency on Windows even when an SDK app passes `tools=[custom_tool]` exclusively.
- **Suggested fix:** Support a lightweight `builtin_tools="none"` (or lazy registrar loading) option on `APIRuntime` for single-purpose SDK agents.
