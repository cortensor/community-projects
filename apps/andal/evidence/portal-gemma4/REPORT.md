# Andal conformance bench

Tasks: long_answer, tool_single. Runs per task per arm: 1.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| portal/gemma4 | 1/3 (33%) [6%–79%] | 1/1 (100%) [21%–100%] | +67 pts | 971.3 | 1612.3 | 9.0 / 4.0 | 2/27 (7%) [2%–23%] -> 4/4 (100%) [51%–100%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | portal/gemma4 |
|---|---|
| long_answer | 1/2 -> 1/1 |
| tool_single | - |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| portal/gemma4 | andal | 11331 | 11331 | 1612.3 | 0/0 |
| portal/gemma4 | raw | 7596 | 7596 | 2517.8 | 0/1 |

## Consistency: pass^k

Chance that all k runs of a task pass (tau-bench), averaged over tasks. Reliability is pass^k staying high as k grows.

| Model | Arm | pass^1 | pass^2 |
|---|---|---|---|
| portal/gemma4 | andal | 1.0 | - |
| portal/gemma4 | raw | 0.25 | 0.0 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| portal/gemma4 | andal | pass: 1 |
| portal/gemma4 | raw | canned: 1, pass: 1, provider_error: 1 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| portal/gemma4 | retry:network: 3, retry:upstream_tool_contract: 3, forced_tool_emulated: 3, failover:portal/oss-20b: 2, tool_call_recovered_from_text: 2, retry:http_502: 1, failover:portal/qwen: 1, failover:portal/gemma4: 1, tool_args_schema_conformed: 1, retry:forced_tool_missing: 1, reask_with_error: 1, forced_tool_call_from_content: 1 | retry:http_503: 11, retry:upstream_tool_contract: 10, retry:network: 4, task_update_normalized: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| portal/gemma4 | 4 | 0 | 16 |
