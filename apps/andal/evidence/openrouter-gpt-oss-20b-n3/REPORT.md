# Andal conformance bench

Tasks: approval, long_answer, structured, subagent, tool_chain, tool_single, typed_args. Runs per task per arm: ?.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| gpt-oss-20b | 10/20 (50%) [30%–70%] | 14/21 (67%) [45%–83%] | +17 pts | 20.8 | 20.8 | 8.3 / 9.4 | 58/167 (35%) [28%–42%] -> 80/197 (41%) [34%–48%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | gpt-oss-20b |
|---|---|
| approval | 2/3 -> 3/3 |
| long_answer | 1/2 -> 1/3 |
| structured | 1/3 -> 1/3 |
| subagent | 3/3 -> 3/3 |
| tool_chain | 1/3 -> 2/3 |
| tool_single | 1/3 -> 2/3 |
| typed_args | 1/3 -> 2/3 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| gpt-oss-20b | andal | 202400 | 14457 | 31.6 | 12/12 |
| gpt-oss-20b | raw | 157140 | 15714 | 47.9 | 10/12 |

## Consistency: pass^k

Chance that all k runs of a task pass (tau-bench), averaged over tasks. Reliability is pass^k staying high as k grows.

| Model | Arm | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|
| gpt-oss-20b | andal | 0.667 | 0.429 | 0.286 |
| gpt-oss-20b | raw | 0.5 | 0.19 | 0.167 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| gpt-oss-20b | andal | invalid_output: 2, pass: 14, provider_error: 4, wrong: 1 |
| gpt-oss-20b | raw | canned: 1, invalid_output: 1, pass: 10, provider_error: 6, wrong: 2 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| gpt-oss-20b | unknown_tool_call_dropped: 3, retry:empty: 3, reask_with_error: 3, task_update_normalized: 2, max_tokens_escalated: 1 | retry:empty: 2, max_tokens_escalated: 1, unknown_tool_call_dropped: 1, retry:upstream_tool_validation_400: 1, task_update_normalized: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| gpt-oss-20b | 0 | 5 | 7 |
