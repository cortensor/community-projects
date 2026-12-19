# What We Learned

Product feedback from building Preflight on `openminion==0.1.27` (Cortensor Hackathon #5). Each item is tied to an observed run or read from the installed package. Ordered by how much it blocked a real builder.

## 1. Make identity truncation visible and configurable

**What happened.** `Agent(instructions=...)` is placed in the `[IDENTITY]` section of the system prompt and cut to the per-phase identity budget: 160 tokens for `decide`, 180 for `act`, 200 for `judge`. Our instruction text (rubric + output contract) was cut off with `...[truncated]` after about 800 characters. Three consecutive attempts returned JSON with invented keys because the model never saw the contract. Setting `context.identity_budget.total_tokens = 3000` in `agents.json` changed nothing: `modules/context/pack/identity.py::apply_identity_budget` computes `total_cap = min(cap_tokens, cfg.total_tokens)`, where `cap_tokens` is the phase budget from `modules/context/schemas/budgets.py`, so the config value can only lower the cap. The manifest reported `budget_cap_tokens: 200, budget_truncated: true`.

**Why it matters.** `examples/sdk/structured_output.py` puts the output instructions in `instructions`. Any builder who writes a real system prompt (rubric, output contract, policy) will hit this silently.

**Suggested fix.**
- Emit a warning log and set a metadata flag (`instructions_truncated: true`, original/kept lengths) when the identity text is truncated.
- Let `context.identity_budget.total_tokens` actually raise the phase cap (`max` instead of `min`, or a separate `system_prompt_tokens` budget), or document that it is a ceiling only.
- In `docs/building-agentic-applications.md`, note that long instructions belong in the user message.

Reproduce: set `instructions` to ~3,000 characters, run one turn with a request logging proxy, and inspect the system message for `...[truncated]`. Or query `.openminion/telemetry/telemetry.db` for `context.manifest.created` and read `identity.budget_cap_tokens`.

## 2. Give the closure judge a retry and show its error

**What happened.** After the act phase produced a complete JSON answer, a separate closure-judge call (`purpose="judge"`, `ClosureJudgment` schema through a `submit_output` tool) failed its structured-output extraction. `_max_attempts_for_schema` returns `1` for `ClosureJudgment`, so one bad structured response ends the turn with:

```
preflight: [act] closure judgment unavailable; turn marked unverified and stopped.
Inspect the closure judge before retrying; earlier tool side effects may exist.
```

The result has `finish_reason: error`, and `Agent` then raised `AgentOutputValidationError` because that error sentence is not the requested JSON. The telemetry event `brain.closure_gate.invalid_structured_output` stores `"removed_fields": ["error"]`, so the validation error is not visible anywhere in the database or the exception.

**Why it matters.** This failed roughly half of our runs while the final answer was long (about 3.2 KB). The act-phase answer was already correct. For an agent that must be "functioning and reproducible", a single judge call should not be able to discard it with an opaque message.

**Suggested fix.**
- Allow at least one repair retry for `ClosureJudgment` (the other structured schemas get 2 attempts; `_schema_sequence` already has the retry machinery).
- If the act phase produced a final answer that validates against the caller's `output_type`, return it with a `closure_unverified` warning instead of an error string.
- Stop redacting `error` for this event (it is a validation message, not a secret) and include the Pydantic error locations in the raised exception.

Reproduce: any run whose final answer is a 2-4 KB JSON object with a clever-schema judge. The failure is model-dependent and intermittent with `gpt-6-astra`; inspect `.openminion/telemetry/telemetry.db` for `brain.closure_gate.invalid_structured_output`.

## 3. Send the structured-output schema to the provider

**What happened.** With `output_type=SubmissionReview`, every request logged at our proxy had `response_format: null`. Validation happens only after the reply in `openminion/api/agent.py::_coerce_output`. The first attempts returned `{"repository": ..., "criteria": [{"evidence": ["..."]}]}` (wrong key, list instead of string). It only became reliable once the app wrote the exact JSON template into the user message.

**Suggested fix.**
- When `output_type` is a Pydantic model and the provider supports `response_format: {"type": "json_schema", ...}`, pass it (with a provider capability flag).
- Otherwise inject the compact schema into the first user message automatically.
- Document that `output_type` is post-hoc validation, and mention the `"<agent name>: "` prefix in `result.text` (our `model_validate_json` failed on it and only the balanced-object fallback saved the day).

## 4. Do not drop quoted conditions when condensing the user message

**What happened.** After the entry phase, the runtime replaced our rubric-bearing message with a `CURRENT TASK` block. In the act prompt the `conditions.rubric` value was cut to the heading line. On two attempts the model answered `{"status": "blocked", "question": "Please provide the nine criterion IDs and their requirements..."}`, asking for a rubric that was in the user message it had just received.

**Suggested fix.** Keep quoted conditions verbatim (they are typed task parameters, not chat history to summarise), or keep the original user message in the act pack next to the condensed block. If a condition is truncated, mark it in the block so the model knows to ask for the full text.

Reproduce: put a list of 9 ids and descriptions in the first user message and inspect the `CURRENT TASK` user message in the second act request. Workaround we shipped: repeat the rubric in the first tool result.

## 5. Forward `providers.<name>.headers` in the OpenAI adapter

**What happened.** `ProviderConfig` in `modules/llm/config.py` defines `headers: dict[str, str] = Field(default_factory=dict)`, but the OpenAI adapter builds headers itself (`Authorization`, `Content-Type`, plus `Accept` for streaming). We found no path where configured headers reach the HTTP request. Our gateway requires `X-Relay-Token` next to `Authorization`, so we had to run a local relay proxy (`scripts/relay_proxy.py`).

**Suggested fix.** Merge `config.get("headers", {})` into the request headers in `modules/llm/providers/openai/adapter.py` (and document precedence against `Authorization`). Until then, either remove the field or document it as unused.

## 6. Small diagnostics fixes that save real debugging time

- `context.manifest.validation_failed` fired with `reason: "llm.call.started not found for 45d37c70-..."` while the matching `llm.call.completed` carried `llm_call_id: 6f02d154-...` for the same judge call. Align the ids or skip the manifest check for the closure-gate call.
- `result.metadata` is a flat string map: `llm_call_counts_by_purpose` and `tool_calls_cumulative` are JSON-encoded strings. Typed fields (or a `result.usage` object) would remove a `json.loads` from every app.
- Document the per-turn LLM call cost. One analysis turn made 8 calls (`entry`, `freshness_classify`, `reflect`, `act` x3, `judge`, finalization) and used 39,658 tokens for a 4-tool review. A single-tool smoke call used 5 calls and about 9.8k tokens. A `minimal` mode or an explicit `freshness="local_only"` hint on `Agent.run` would cut this for local workflows.

## 7. What worked well and should stay

- `forced_tools=["collect_repo_facts"]` made the first tool call deterministic.
- `@tool` classification: omitting `min_scope` on `write_report` was enough to get an approval pause, and `approval_callback(tool_name, args, approval_id)` gave us exactly what a CLI needs to ask a human.
- Tool result secret redaction (`[REDACTED]`) worked without configuration.
- `result.stats` and `run_id` are a good minimal run summary for logs.
- The `openai` provider preset with `base_url` and `tool_call_strategy: "native"` worked against a plain OpenAI-compatible relay with no code changes in the SDK.
