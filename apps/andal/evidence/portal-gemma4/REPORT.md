# Andal conformance bench

Tasks: approval, long_answer, structured, subagent, tool_chain, tool_single, typed_args. Runs per task per arm: 1.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| portal/gemma4 | 3/9 (33%) [12%–65%] | 2/7 (29%) [8%–64%] | -5 pts | 971.3 | 1285.1 | 10.3 / 6.1 | 13/93 (14%) [8%–22%] -> 30/43 (70%) [55%–81%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | portal/gemma4 |
|---|---|
| approval | 1/2 -> 1/1 |
| long_answer | 1/2 -> 1/1 |
| structured | 0/1 -> 0/1 |
| subagent | 1/1 -> 0/1 |
| tool_chain | 0/1 -> 0/1 |
| tool_single | 0/1 -> 0/1 |
| typed_args | 0/1 -> 0/1 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| portal/gemma4 | andal | 80626 | 40313 | 4600.3 | 3/4 |
| portal/gemma4 | raw | 42667 | 14222 | 3294.6 | 3/5 |

## Consistency: pass^k

Chance that all k runs of a task pass (tau-bench), averaged over tasks. Reliability is pass^k staying high as k grows.

| Model | Arm | pass^1 | pass^2 |
|---|---|---|---|
| portal/gemma4 | andal | 0.286 | - |
| portal/gemma4 | raw | 0.286 | 0.0 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| portal/gemma4 | andal | invalid_output: 1, pass: 2, provider_error: 1, timeout: 1, wrong: 2 |
| portal/gemma4 | raw | canned: 2, invalid_output: 1, pass: 3, provider_error: 2, timeout: 1 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| portal/gemma4 | retry:upstream_tool_contract: 16, forced_tool_emulated: 16, reask_with_error: 14, forced_tool_call_from_content: 13, retry:network: 12, retry:forced_tool_missing: 12, cooldown_skip:portal/gemma4: 10, failover:portal/oss-20b: 9, failover:portal/qwen: 3, failover:portal/gemma4: 3, tool_call_recovered_from_text: 3, tool_args_schema_conformed: 3, retry:forced_tool_args_incomplete: 2, retry:http_503: 2, retry:http_502: 1, tool_args_extra_dropped: 1 | retry:upstream_tool_contract: 40, retry:http_503: 22, retry:network: 18, task_update_normalized: 2, tool_call_recovered_from_text: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| portal/gemma4 | 19 | 1 | 100 |
