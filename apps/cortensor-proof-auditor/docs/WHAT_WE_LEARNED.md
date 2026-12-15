# What We Learned — OpenMinion `0.1.27` DX & Building-Block Findings

These findings come directly from building, testing, and running `cortensor-proof-auditor` on **`openminion==0.1.27`** (Python `3.12.0`, Windows 11, local `ollama` `qwen2.5:1.5b` + `pytest`).

---

## 1. Empty `OpenMinionConfig()` Fails Fast Without a Default Agent Profile

- **What happened:** Constructing `OpenMinionConfig()` in Python and passing it directly to `APIRuntime.from_config(config=OpenMinionConfig(), home_root=..., data_root=...)` raised:
  ```text
  openminion.base.config.core.ConfigValidationError: OpenMinionConfig.agents is empty;
  no default agent is available. Post-CSC configs must populate the 'agents' catalog.
  See docs/reference/config-shape-migration-2026.md.
  ```
- **Why it matters:** Python SDK users bootstrapping an isolated `APIRuntime` programmatically (e.g. for CLI tools, CI tests, or hackathon apps) naturally expect `OpenMinionConfig()` to produce a minimal valid config or expose a factory helper like `OpenMinionConfig.minimal(provider="ollama", model="...")`.
- **Workaround used:** Populated `cfg.default_agent = "proof-auditor"` and `cfg.agents["proof-auditor"] = AgentProfileConfig(name="proof-auditor", ...)`.
- **Suggestion:** Add a first-class helper `OpenMinionConfig.single_agent(agent_id="default", provider="ollama", model=...)` to the public top-level SDK exports.

## 2. `AgentProfileConfig.name` vs. `agents` Dict Key Mismatch Causes `UnknownProfileError`

- **What happened:** When `cfg.agents["proof-auditor"]` had `AgentProfileConfig(name="Cortensor Proof Auditor", ...)` and `Agent(name="cortensor-proof-auditor", runtime=runtime)` was invoked without `agent_id="proof-auditor"`, `runtime.resolve_agent_profile(...)` raised:
  ```text
  openminion.base.config.base.UnknownProfileError: Unknown agent profile 'Cortensor Proof Auditor'.
  Valid profiles: 'proof-auditor'.
  ```
- **Why it matters:** Developers expect `AgentProfileConfig.name` to be a human-readable display name while the `cfg.agents` dictionary key (or `agent_id`) serves as the canonical lookup ID.
- **Workaround used:** Matched `AgentProfileConfig.name`, `cfg.agents` key, `cfg.default_agent`, and `Agent(agent_id=..., name=...)` to the same slug (`"proof-auditor"`).
- **Suggestion:** Resolve profiles strictly by `agent_id` / dict key (falling back to `config.default_agent`), and treat `AgentProfileConfig.name` as a display label only.

## 3. Provider-Prefixed Model Strings (`ollama/<model>`) Trigger Repeated HTTP 404 Retries

- **What happened:** Passing `model="ollama/qwen2.5:1.5b"` into `Agent(..., model="ollama/qwen2.5:1.5b")` when `provider="ollama"` was already configured caused OpenMinion to POST `"model": "ollama/qwen2.5:1.5b"` verbatim to `http://127.0.0.1:11434/api/chat`, resulting in HTTP `404 Not Found` (`model 'ollama/qwen2.5:1.5b' not found`). Furthermore, the provider retry loop retried the deterministic 404 multiple times (8 requests observed in logs) before raising `ProviderError`.
- **Why it matters:** Many multi-provider SDKs (LiteLLM, OpenRouter, PydanticAI) accept `provider/model` notation, and retrying HTTP 404 model-not-found wastes latency.
- **Workaround used:** Passed the bare Ollama tag (`model="qwen2.5:1.5b"`) to `Agent(...)` while keeping `provider="ollama"` on `AgentProfileConfig`.
- **Suggestion:**
  1. Strip a redundant `<provider>/` prefix when it matches the active provider (or document clearly that `model` must be unprefixed for `ollama`).
  2. Treat HTTP `404` model-not-found responses from Ollama as non-retryable terminal errors.

## 4. `forced_tools` + `enforce_required_tool_call=True` Can Return `completed` With `tool_calls=0` on Small Local Models

- **What happened:** In our live `ollama` (`qwen2.5:1.5b`, `tool_call_strategy="fallback"`) run (`run_id: fd2f9d266891475685a6b50ab9d37ad1`), we configured `forced_tools=["scan_workspace_rules", "inspect_project_manifest"]` and `cfg.runtime.tool_selection.enforce_required_tool_call = True`. After `3` LLM calls (`4,406` input tokens, `676` output tokens, `76,044 ms`), `Agent.run()` returned `run_state="completed"` with `stats["tool_calls"] == 0`. Instead of invoking the tools, the 1.5B model fabricated a Markdown summary claiming `Verdict: PASS, Score: 100` while our deterministic ground-truth scanner actually scored `60/100` (detecting intentional security test fixtures in `tests/test_rules.py`).
- **Why it matters:** This is a textbook proof-of-execution safety hazard for agent workflows running on smaller or local models. If `forced_tools` is set and `enforce_required_tool_call=True`, silently completing with `tool_calls=0` lets hallucinated audit/verification claims pass as completed turns.
- **Workaround used:** `cortensor-proof-auditor` always pairs the OpenMinion `AgentRunResult` with the deterministic ground-truth `AuditScorecard` in `AuditExecutionBundle` so hallucinated model text can never override factual scan verdicts.
- **Suggestion:** When `forced_tools` is non-empty and `enforce_required_tool_call=True`, either raise a typed `ForcedToolNotCalledError` (or mark `run_state="failed_forced_tool_missing"`) if any forced tool has 0 executions before turn completion.

## 5. Local-First `ollama` Provider (`requires_credential: false`) Works Smoothly for Zero-Cost Reproducible Runs

- **What worked well:** `openminion setup --list-providers --json` clearly surfaced `ollama` with `requires_credential: false`, and once `AgentProfileConfig` + unprefixed model name were wired, `APIRuntime.from_config(...)` cleanly initialized SQLite memory migrations (`v1`–`v10`), Alembic baseline, tool registry (`106` built-in + `3` custom `@tool` functions), active-state prompt composition (`ASPM-05`), and live Ollama inference on Windows/Python 3.12 with zero API keys and zero spend.
- **What worked well for security:** Separating `@tool(..., dangerous=False, idempotent=True)` read-only scanners from `@tool(..., dangerous=True)` report writers paired cleanly with `ActionPolicyConfig(mode="auto", default_action="require_confirm", allow_read_only_without_prompt=True)` and `approval_callback`.

## 5. High-Leverage Diagnostics Already Built Into `APIRuntime`

- Methods like `runtime.runtime_posture()`, `runtime.capability_report()`, `runtime.capability_runtime_diagnostics()`, `runtime.tool_inventory_report()`, and `runtime.model_connection_catalog()` are genuinely useful for debugging and CI verification, and deserve a dedicated quickstart section in the OpenMinion 0.1 Python SDK docs.
