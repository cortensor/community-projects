# What we learned

All of this comes from real traffic recorded by the Andal ledger, using OpenMinion 0.1.27 against gpt-oss-20b through OpenRouter.

1. **One user turn costs 7–10 LLM calls.** Per bench task we measured 7.0 calls (raw) and 8.1 calls (andal). They include a freshness classifier with a forced `submit_output`, the action call with a `task_update`, and a closure judge. Every one of them is a chance for a small model to break the turn, so per-call reliability compounds: 95% per call over 8 calls is about 66% per turn.

2. **Provider-side tool validation is a hidden failure source.** Groq (behind OpenRouter) validates sampled tool calls against the schema and returns HTTP 400 `tool_use_failed`. In the pilot this hit 10 raw-arm calls. A plain resample usually passes, which is why `retry:upstream_tool_validation_400` is the gateway's most frequent repair (openminion#1230).

3. **The system prompt names tools the request does not offer.** The model then calls `respond` or `clarify` inside a `submit_output`-only call. Andal drops the unknown call and resamples (`unknown_tool_call_dropped`, openminion#1273).

4. **The canned "Please restate the current task" is usually a contract slip, not a model refusal.** The traces show gpt-oss-20b sending `task_update.operation = "update"` while the prompt says `CURRENT TASK: absent`. OpenMinion rejects that and replaces the whole answer with the canned clarify, even when the answer itself was already correct (openminion#719, #895). Andal rewrites only the unambiguous cases: update→start on an absent task, a missing objective, the revision, and a non-verbatim user_quote.

5. **"closure judgment unavailable" can come from one null field.** The model's closure verdict was right (`satisfied: true`, with the correct final answer), but it sent `"memory_use_refs": null` for a non-nullable optional array, so the whole judgment was discarded and the turn was marked unverified. Andal omits nulls for non-nullable optionals, drops unknown keys, and coerces `"true"` and `"45"`. It never invents required values.

6. **An invalid `min_scope` crashes late.** With `@tool(min_scope="WORKSPACE_WRITE", dangerous=True)`, the decorator accepted the scope and the approval callback was asked. The turn then died with `State machine error: RUNTIME_ERROR: 'WORKSPACE_WRITE'` and the tool never ran. This is related to openminion#1105 and #1124, but worse: there it is a silent reclassification, here it is a crash after approval. `andal lint` flags it statically.

7. **Answers contain Unicode look-alikes.** gpt-oss-20b wrote order ids with U+2011 (non-breaking hyphen): "O‑11". Naive string checks fail, and so do downstream parsers. Our bench normalizes text before checking, and so should agents that pass ids on.

8. **Reasoning models can spend the whole `max_tokens` on reasoning** and return empty content with `finish_reason=length`. The gateway doubles the budget once (`max_tokens_escalated`), and the doctor turns repeated escalations into a `max_tokens_floor` suggestion.

9. **Config pitfall:** in `agents.json`, `model_connections` must be keyed by the provider name. Otherwise OpenMinion ignores the connection and sends `providers.<name>.model`, which in our case was the literal string `andal`, to the upstream.

10. **Exceptions inside `approval_callback` are swallowed** (openminion#852). The trust gate therefore catches everything itself, records an `error_deny` receipt, and returns False. A crashing validator can never become an approval.

11. **Cortensor Portal validates tool arguments server-side, and a violation costs the whole response.** On `oss-20b`, forced `submit_output` calls (OpenMinion's internal classifier and judge) often came back as HTTP 502 `model_tool_contract_violation`, with no arguments to repair. That 502 also counts against the free quota. Andal's fix is to resample the forced call as plain JSON without native tools, then rebuild the tool call locally and conform it to the schema (`forced_tool_emulated`). It runs in the same pass as the repairs from findings 4 and 5.

12. **Portal latency shapes agent design.** We measured 24–160 s for single calls, with a cold start of about 160 s, and some calls took over 300 s through retries. Meanwhile one OpenMinion turn makes 7–10 calls. Default timeouts (OpenMinion's 240 s provider timeout, our original 180 s per turn) end turns early. With the free plan's 100 requests per rolling 2 hours, one 7-task A/B pass (~110 calls) has to be split across windows. `andal bench` appends results, so it can run in chunks. The Portal's own status page agreed. On 2026-12-18 it showed "Partial service disruption", and for the last 7 days a 45.9% success rate (1,564 of 3,409 requests), p50 latency of 23.6 s and p95 of 436.6 s. On a network like that, a client-side layer that classifies, retries and repairs is a requirement, not an extra. The free-plan quota counts tokens (200k per rolling 2 h, 2M per week), and failed upstream requests also count.
