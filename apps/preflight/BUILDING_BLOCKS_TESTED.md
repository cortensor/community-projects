# Building Blocks Tested

Environment: `openminion==0.1.27`, Python 3.12.16, Linux. Model: `gpt-6-astra` through an OpenAI-compatible relay endpoint exposed locally by `scripts/relay_proxy.py` (see "Models"). All statements below come from real runs on 2026-12-19; no component was tested with mocked model responses.

Recorded run used for the quotes: `python -m preflight examples/sample-submission --out PREFLIGHT_REPORT.md --approve --session preflight-demo3`.

- session: `preflight-demo3`
- run id: `62e0c1474076476d93fe9c8ddc260d7c`
- result: verdict `not_ready`, score 40/100, 9 criteria, 3 top fixes
- turn stats: 70,298 ms, 39,658 tokens, 8 LLM calls, 4 tool calls (analysis turn)

The demo video (`docs/demo.mp4`) shows a second recorded run (`--session preflight-video`): attempts 1 and 2 ended with the closure-gate error and were retried automatically, attempt 3 returned the review (verdict `not_ready`, score 47/100), and the write turn printed the approval request `write_report (call_WhvvlcEMvBse21RrkjN1XJqf)`, wrote the report, and printed `session: preflight-video-retry2`, `44,821 tokens`, `9 LLM calls`, `4 tool calls`, `75,523 ms`, `attempts: 3`.

## Used and what worked

### Agent execution
- `Agent(config_path=..., instructions=..., tools=[...], forced_tools=[...], output_type=SubmissionReview, session_id=...)` inside a `with` block.
- `agent.run_stream(prompt, timeout_seconds=240, on_delta=...)` for the analysis turn and `agent.run(...)` for the write turn.
- `forced_tools=["collect_repo_facts"]` reliably made the first model action a `collect_repo_facts` call. The second act call let the model choose between the two read-only tools; with the rubric facts it called `read_repo_file` three times (BUILDING_BLOCKS_TESTED.md, main.py, requirements.txt).
- `result.stats` (`llm_calls`, `tool_calls`, `input_tokens`, `output_tokens`, `duration_ms`) and `result.run_id` / `result.session_id` were enough to print a run summary without touching the database.

### Models
- Provider preset `openai` with `provider_config_overrides` (`base_url`, `model`, `api_key_env`, `tool_call_strategy: "native"`).
- `tool_call_strategy: "native"` produced native `tool_calls` from the relay model. With the default `"hybrid"` the same model sometimes returned its own JSON text resembling a tool call (`{"tool_calls":[{"name":"repo_stats",...}]}`), which the runtime then had to recover from.
- The model used all nine rubric ids and produced evidence grounded in the tool output, including the redacted secret hit.

### Tools
- `@tool(min_scope="READ_ONLY", idempotent=True)` for `collect_repo_facts` (no arguments) and `read_repo_file(rel_path, max_chars)`.
- Zero-argument decorated tools work and are exposed with an empty object schema.
- Tools were defined as closures inside the run function, so they only see the one repository being reviewed.
- `read_repo_file` enforces path containment, binary rejection and the 1 MB limit in Python; the model could not read outside the repository.
- Secret redaction in the tool result worked: the line `API_KEY = "demo-key-value-..."` from the sample repository reached the model as `[REDACTED]`. The model still flagged the finding from the deterministic scan fields.

### Structured output
- `output_type=SubmissionReview` (Pydantic v2 model with list/string coercion and a validator that fills missing rubric ids). The final answer validated on the successful attempt.
- The reply text is prefixed with the agent name (`preflight: {...}`), and `Agent` still recovered the JSON through its balanced-object fallback in `openminion/api/agent.py::_coerce_output`.
- Catch: the schema is not sent to the provider. Structured output only worked after we wrote the exact JSON template into the user message (see What We Learned #3).

### Permissions and human approval
- Turn 2 uses `@tool def write_report()` with no `min_scope`. It is classified WRITE_SAFE and not idempotent, so the runtime paused for confirmation.
- `approval_callback(tool_name, args, approval_id)` was called once with `tool_name="write_report"`, `approval_id="call_816uHfyKhxQyX5MrE8NUR74q"`. Returning True let the tool run; the turn then replied `preflight: Saved the Preflight report to ...` and the file existed on disk.
- `--deny` returns False from the same callback; the turn replied `preflight: Confirmation denied. The action was not run.`, the file was not created, and the CLI printed the report as `NOT written` (exit code 3). Verified in a separate run (`preflight-deny1`, run `0963491f020b47a5b4bc7a93de39c366`).
- The write tool takes no arguments, so the approval preview cannot leak or alter the report body. The path and Markdown content are fixed by the application before the model decides to call the tool.

### Sessions
- A stable session id per repository (`preflight-<repo-slug>`) is reused across runs; retries use `...-retry1`, `...-retry2` so a failed thread is not resumed by accident.
- The write turn uses `<analysis session>-write` so approval and file writes stay separate from the review conversation.

### Memory
- In the probe runs where we printed `result.metadata`, every turn carried `memory_capture_state: succeeded`, `memory_capture_output_count: 1` and a `memory_capture_bundle_result` with a candidate record id (`cand_...`). We did not rely on memory for business state; the report is rendered from the validated review and deterministic facts.

### Diagnostics
- Events read from `.openminion/telemetry/telemetry.db` after runs: `brain.closure_gate.started`, `brain.closure_gate.invalid_structured_output`, `brain.closure_gate.failed`, `llm.call.completed` (purpose, model, token usage), `context.manifest.validation_failed`.
- The successful analysis turn made 8 LLM calls with purposes `entry`, `freshness_classify`, `reflect`, `act` x3, `judge` (plus finalization) for 39,658 tokens.
- A simple two-tool agent turn is not one model call: in an earlier probe a single tool call took 5 LLM calls and about 9.8k tokens.

## What did not work or was rough

1. **`Agent(instructions=...)` was silently truncated to about 800 characters.** The first prompt carried the rubric and the JSON contract in `instructions`. Request dumps showed `[IDENTITY] ... ...[truncated]` at about 800 characters and the template never reached the model, so three attempts in a row returned JSON with invented keys (`repository` instead of `repo`, `evidence` as a list). Setting `context.identity_budget.total_tokens = 3000` did not raise the cap: the manifest still reported `budget_cap_tokens: 200, budget_truncated: true`. Workaround used: one short identity line in `instructions`, full contract in the user message, rubric repeated in the `collect_repo_facts` tool result. See What We Learned #1.
2. **Closure gate hard failure.** With a longer final answer (about 3.2 KB JSON) the turn repeatedly ended with `preflight: [act] closure judgment unavailable; turn marked unverified and stopped...` and `finish_reason: error`, even though the act call had returned valid JSON. The closure judge gets exactly one attempt (`_max_attempts_for_schema` returns 1 for `ClosureJudgment`), and the telemetry event redacts the actual error (`"removed_fields": ["error"]`). Preflight now retries the turn. Shortening the final answer (dropping a per-criterion `fix` field) made the recorded run succeed on the first attempt. See What We Learned #2.
3. **`output_type` is client-side only.** Request bodies logged at the proxy had `response_format: null` on every call. Without an explicit template in the prompt the model did not produce the Pydantic shape.
4. **Task context condensation dropped the rubric.** In the act phase the runtime replaces the user message with a `CURRENT TASK` block whose `conditions` quote parts of the original message. On two attempts the quoted rubric was cut to its introduction, and the model replied `{"status": "blocked", "question": "Please provide the nine criterion IDs..."}`. Preflight treats that reply as unusable and retries; repeating the rubric inside `collect_repo_facts` output fixed the recorded run.
5. **`ProviderConfig.headers` is declared but not forwarded.** `modules/llm/config.py` defines a `headers` field on provider config, but the OpenAI adapter builds its own `Authorization` and `Content-Type` headers only. Our gateway requires an extra `X-Relay-Token` header, so we ran `scripts/relay_proxy.py` on 127.0.0.1 and pointed `base_url` at it.
6. **Telemetry correlation gap.** A closure-judge call produced `context.manifest.validation_failed` with `reason: "llm.call.started not found for 45d37c70-..."`, while the matching `llm.call.completed` carried a different `llm_call_id` (`6f02d154-...`). Reading the failure required cross-checking ids by hand.
7. **Verbose result metadata.** `AgentRunResult.metadata` is a large string map (memory capture bundle, terminal capture receipt, tool summaries). Useful, but several fields duplicate JSON-encoded strings and there is no typed accessor for `llm_call_counts_by_purpose` or `tool_calls_cumulative`.

## Not tested

- Cortensor Portal and Gemma4 (no Portal access; optional for qualification).
- Skills (`SKILL.md`), tasks, delegation/subagents, handoffs, and A2A/MCP surfaces: Preflight does not need them.
- Streaming token deltas: `run_stream` was used only with an `on_delta` callback that summarised events; token-level chunks were not displayed.
- Long-running or multi-turn memory recall across days.
