# Andal conformance bench

Tasks: approval, long_answer, structured, subagent, tool_chain, tool_single, typed_args. Runs per task per arm: 1.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| gpt-oss-20b | 6/7 (86%) [49%–97%] | 6/7 (86%) [49%–97%] | +0 pts | 18.8 | 15.1 | 7.0 / 8.1 | 26/49 (53%) [39%–66%] -> 36/57 (63%) [50%–74%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | gpt-oss-20b |
|---|---|
| approval | 1/1 -> 1/1 |
| long_answer | 0/1 -> 1/1 |
| structured | 1/1 -> 1/1 |
| subagent | 1/1 -> 1/1 |
| tool_chain | 1/1 -> 0/1 |
| tool_single | 1/1 -> 1/1 |
| typed_args | 1/1 -> 1/1 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| gpt-oss-20b | andal | 89472 | 14912 | 20.5 | 4/4 |
| gpt-oss-20b | raw | 63627 | 10604 | 20.7 | 4/4 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| gpt-oss-20b | andal | pass: 6, wrong: 1 |
| gpt-oss-20b | raw | pass: 6, provider_error: 1 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| gpt-oss-20b | retry:upstream_tool_validation_400: 5, unknown_tool_call_dropped: 3, retry:empty: 3, forced_tool_call_from_content: 1, retry:http_502: 1, max_tokens_escalated: 1 | retry:upstream_tool_validation_400: 10, unknown_tool_call_dropped: 1, retry:empty: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| gpt-oss-20b | 1 | 3 | 10 |
