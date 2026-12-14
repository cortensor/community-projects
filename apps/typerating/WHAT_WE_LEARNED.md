# What We Learned

Everything below comes from ride `qwen3-14b` (`runs/qwen3-14b/`): OpenMinion 0.1.25, Qwen3-14B 4-bit on `mlx_lm.server`, Apple M4 Pro, greedy decoding, 5 variants per manoeuvre. Every claim points at a file in that folder. Five variants is a small sample: read the rates as "how often, roughly", not as a benchmark.

## 1. Where the raw loop passes and the SDK path fails

The raw loop (no SDK, same task, same tools, same checker) passed 35 of 35 graded trials; its three session rows share one code path, so that is 25 independent trials. Its M3 prompt adds "Return only the JSON object.", and all five M3 replies also pass strict `Review.model_validate_json`. Its M5 is a single chat, a baseline rather than a delegation control. The stock SDK passed 24 of 40, the SDK behind the one-field shim 26 of 40. All 16 stock failures are variants the raw loop passed, so the card files them under `sdk-path`, not `model`. For a builder choosing a local model, that changes the decision: Qwen3-14B is not too weak for structured output or a two-turn conversation; those break on the way through the SDK.

Every one of the 80 stock and shim trials ends the same way when OpenMinion gets the recorded model replies back from a local stub instead of a model (`python -m typerating.replay runs/qwen3-14b all`, results in `replay.jsonl`). That makes each failure on the card reproducible without a GPU, which is how the drafts in `upstream/` cite it. It does not say whose fault a failure is; the raw arm is the evidence for that.

A second, partial ride on `mlx-community/Qwen2.5-1.5B-Instruct-bf16` (`runs/qwen2.5-1.5b/`: raw arm on all eight manoeuvres, stock on M1 and M2 only) shows the split working the other way. In M2 the raw loop failed 5 of 5: in every variant the small model called both tools in the same turn and passed an invented id (`"12345"`, `"customer_id_of_joon"`) to the second, so the total was wrong. The stock SDK passed 3 of 5 by running the calls one step at a time; the other two hit the 300-second turn timeout. So the card files those two under `model`, and the SDK path earned its cost on this row. The remaining stock trials ran while another GPU job held memory and ended in a Metal out-of-memory error; they are kept in `results_infra_errors.jsonl` and left off the card.

## 2. One question costs 7 model requests and about 17,000 prompt tokens

`M1` asks for one order status through one tool. Per question (5 trials, `card.json`):

| | stock SDK | raw loop |
|---|---|---|
| model requests | 7 | 2 |
| prompt tokens | 17,105 | 426 |
| median wall time | 94.0 s | 5.3 s |

The wiretap tags each request with its purpose. Across the five M1 trials: 10 structured sidecar calls (fact extraction, the `submit_output` request that #746 describes), 15 tool steps, 5 freshness classifications and 5 completion checks (#777). The prompt-prefix cache covered 45 % of prompt tokens. On a hosted model this is a price; on a laptop it is the difference between a 5-second and a 94-second answer.

Suggestion: an `Agent(lean=True)` or documented per-agent switches that drop the sidecar, freshness and completion requests for tool-only agents, and a `stats.requests_by_purpose` field so builders can see this without a proxy.

## 3. Structured output fails behind a misleading error

`M3`: `Agent(output_type=Review)` with no tools, asked to review a one-line PR description. Stock passed 2 of 5. In all three failures (`wire_stock.jsonl`, tags `qwen3-14b|stock|M3_structured|1..3`):

1. The second request of the turn (the first is the `submit_output` sidecar) offered eight internal action tools (`tool_request`, `respond`, `coding`, `plan`, `research`, `decompose`, `clarify`, `review_diff`) plus the `task_update` and `freshness` sidecars.
2. The model filled `freshness.needs_live_data: true` and called `github.fetch_pr`, a tool name that was never offered, with `task_update.set_conditions` quoting `"0"` or `"1"`, text that is not in the user message.
3. The runtime answered with the canned `openminion: I could not safely update the task conditions...`.
4. `output_type` then tried to parse that sentence as JSON and raised `AgentOutputValidationError ... json_invalid`.

A developer sees a JSON parsing error. The cause is a task-condition gate two layers earlier, triggered by a tool call to a name that does not exist. Related: #927 (`question_quote`), #990 (`AgentOutputValidationError` drops stats and ids), #1024 (`output_type` schema with custom tools). We found no open issue for a call to an unoffered tool name being routed into the task-condition path instead of a "tool not found" reply the model could recover from.

Suggestion: when the turn ends in a canned reply, raise or return that state (`result.status == "clarify"` or a `TaskConditionRejected` error) before `output_type` validation; and answer unknown tool names with a tool error message to the model.

The shim arm (same SDK, `question_quote` removed from the injected schema, #927) also passed 2 of 5, on the same two variants. The canned reply went away, and the failure moved one step later: the call to `github.fetch_pr` now came back as an error, the model apologised, retried through `tool_request`, wrote `<finalization_status>{"status":"blocked"...` as plain text up to nine times, and ended asking for the pull request details (`clarify` in variants 1 and 3, plain text in variant 2). That rules out #927 for M3. What remains: an agent with `output_type` and no tools still gets the browsing toolset and a freshness sidecar, and a 14B model takes the hint. Greedy decoding made it repeatable: variants 1 to 3 failed on both SDK arms, variants 0 and 4 passed on both.

## 4. `session_id` alone does not carry turn 1 into turn 2

`M4`: two `Agent` instances with the same `session_id`, in one process. Turn 1 says "Please remember this: my deployment code word is basalt." Turn 2 asks for the word. Stock: 0 of 5 (four answered "The deployment code word is not provided in the available information", one ended in `EMPTY_PROVIDER_RESPONSE`). Raw loop, which keeps the message list: 5 of 5.

`M4s` is the control we added after M4 failed: one `Agent`, two `run` calls, the shape of the official `examples/sdk/sessions.py` ("shared session continuity"). Stock: also 0 of 5.

Evidence:

- `state/openminion.db` holds both inbound messages under the right session row. Persistence works.
- Each `run` got its own `thread_id` (`<session>:<32 hex>`) in the `messages` table, and history is assembled per thread.
- The turn-2 prompt on the wire (`wire_stock.jsonl`, tag `qwen3-14b|stock|M4s_same_agent|1`, last request) is a 1,257-character system block, a 16,785-character runtime block, `CURRENT TASK: absent (revision 0)` and the new question. "basalt" is not in it.

This is #941 ("without a `thread_id`, every `run()` starts a new thread"), fixed on `dev` with `Agent.run(resume=True)` but not in the 0.1.25 release we tested. #896 is the cross-process report of the same root. What the card adds is the cost: in M4s, a 14B model that recalls the word 5 of 5 times without the SDK answers "not provided" in all 10 SDK trials (stock and shim), and the shipped example demonstrates the failing shape. Across M4 and M4s, the SDK arms failed 20 of 20 (19 "not provided", 1 `EMPTY_PROVIDER_RESPONSE`).

`M4t` flies the workaround on 0.1.25: pass `thread_id=first.thread_id` to the second `run`.

| `M4t`, 5 variants | passed | failed |
|---|---|---|
| stock | 2 | 1 canned task-condition reply, 2 `EMPTY_PROVIDER_RESPONSE` |
| shim | 4 | 1 canned task-condition reply |
| raw loop | 5 | — |

The workaround fixes the history: in every M4t trial that reached turn 2, the word was in the turn-2 prompt. Two kinds of failure remain:

- Turn 1, stock variants 1 and 3: "Please remember this" makes the model write tool-call JSON that `mlx_lm.server` cannot parse (`Failed to parse tool call ... Expecting ',' delimiter` at around character 600; the 12 warnings are in `runs/qwen3-14b/server_parse_warnings.log`). The SDK retries, then raises `EMPTY_PROVIDER_RESPONSE`. Both variants passed on the shim arm.
- Turn 2, variant 0 on both SDK arms: the word is in the prompt, the model calls `memory.search` (not offered), and the turn ends in the canned task-condition reply.

With greedy decoding, a smaller tool schema changes what the model writes, so the shim result says the turn-1 parse failures depend on the schema the SDK injects. It does not prove that `question_quote` (#927) causes them, and the turn-2 canned reply survived without it.

Suggestions: ship `resume=True`; until then, make `examples/sdk/sessions.py` pass `thread_id` and say in the `Agent.run` docstring that a bare `session_id` starts a new thread each call.

## 5. The examiner: a long answer cut to an excerpt, then a turn out of token budget

The examiner (an OpenMinion `Agent` that reads the card) wrote a 2,636-character verdict with one rating per row. That full text is in the model's response on the wire (`wire_examiner_v1_text_only.jsonl`, 8th request). `result.text` held 338 characters: the first two sentences of its closing summary paragraph. The model then sent `submit_output` with `status: final_answer` and a one-line reasoning. We kept that run as `VERDICT_v1_text_only.md`. The closest open issue is #602 (truncated responses reported as a normal stop); we did not find a report of a finished answer being cut to an excerpt. We saw it once and did not chase the code path.

The examiner now records each rating through a `record_verdict` tool, so the ratings survive whatever happens to the final text. That tool is not read-only, and `approval_callback` approves it and nothing else, which is also how we use the permission block.

The second version then ran out of budget. After 20 model requests (three tool calls per row) the turn stopped with "The task, messages and tool schemas exceed the remaining token budget. Split the task or increase its budget before continuing." Five rows were rated, three were not (`VERDICT_v2_budget.md`, `wire_examiner_v2_budget.jsonl`). `Agent` has no budget parameter, so the fix had to be ours: one `row_facts` tool instead of two, and no extra calls for rows that passed everywhere. A per-run token budget on `Agent.run` would let an application size this itself.

The third version (`VERDICT.md`) finished within budget and rated 7 of 8 rows. It skipped M6 (the report lists it under "Rows the examiner did not rate"), and it put issue numbers into `reason` instead of the `issues` argument, so the Upstream column is empty. Its grounding check flagged one number, a "0" from "0 stock failures"; that was our checker, which did not allow 0, and it is fixed. A 14B examiner is useful as a first pass over the card, not as the final word.

## 6. What worked

- Delegation (`subagent`, M5): 5 of 5, 3 requests per trial.
- Permissions (M6): for a write tool without a read-only scope, `approval_callback` was called in 5 of 5 trials, we returned `False`, and the tool body never ran.
- Tools and tool chains (M1, M2): 10 of 10, just slow (section 2).
- The same results on the shim arm (M5, M6, M1, M2: 20 of 20), so removing `question_quote` broke nothing we measured.

## 7. Running OpenMinion on a local MLX server

- `mlx_lm.server` defaults to 512 completion tokens. With Qwen3 thinking on, the budget ran out inside the tool-call JSON and turns ended in a 90-second `TurnTimeoutError`. `scripts/serve_local.sh` turns thinking off and raises the limit to 2048.
- An Anaconda Python picked up MPICH and MLX hung at start; a uv-managed CPython 3.12 venv fixed it.
- When another GPU job ran on the same machine, the server died with a Metal out-of-memory error and every following trial failed in 5 seconds with `PROVIDER_ERROR ... generation thread died`. Those trials are kept in `results_infra_errors.jsonl` and were flown again after the other job finished; they are not in the card.

## Reproduce one finding in five minutes

Five minutes of model time once the weights (about 8 GB) are downloaded.

```sh
sh scripts/serve_local.sh &
until curl -sf http://127.0.0.1:8765/v1/models >/dev/null; do sleep 5; done
python -m typerating.ride --model mlx-community/Qwen3-14B-4bit --label repro --variants 1 \
  --arms raw,stock --manoeuvres M4s_same_agent
python -m typerating.card runs/repro
```

## Upstream issues referenced

- #567: https://github.com/openminion/openminion/issues/567
- #602: https://github.com/openminion/openminion/issues/602
- #719: https://github.com/openminion/openminion/issues/719
- #746: https://github.com/openminion/openminion/issues/746
- #777: https://github.com/openminion/openminion/issues/777
- #809: https://github.com/openminion/openminion/issues/809
- #870: https://github.com/openminion/openminion/issues/870
- #896: https://github.com/openminion/openminion/issues/896
- #927: https://github.com/openminion/openminion/issues/927
- #941: https://github.com/openminion/openminion/issues/941
- #990: https://github.com/openminion/openminion/issues/990
- #1024: https://github.com/openminion/openminion/issues/1024
