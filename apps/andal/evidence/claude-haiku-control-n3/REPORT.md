# Andal conformance bench

Tasks: approval, long_answer, structured, subagent, tool_chain, tool_single, typed_args. Runs per task per arm: 3.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| claude-haiku | 16/21 (76%) [55%–89%] | 19/21 (90%) [71%–97%] | +14 pts | 9.8 | 9.9 | 4.0 / 4.9 | 83/83 (100%) [96%–100%] -> 103/103 (100%) [96%–100%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | claude-haiku |
|---|---|
| approval | 2/3 -> 3/3 |
| long_answer | 3/3 -> 3/3 |
| structured | 3/3 -> 3/3 |
| subagent | 2/3 -> 3/3 |
| tool_chain | 3/3 -> 3/3 |
| tool_single | 1/3 -> 1/3 |
| typed_args | 2/3 -> 3/3 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| claude-haiku | andal | 429812 | 22622 | 10.6 | 12/12 |
| claude-haiku | raw | 400954 | 25060 | 11.9 | 10/12 |

## Consistency: pass^k

Chance that all k runs of a task pass (tau-bench), averaged over tasks. Reliability is pass^k staying high as k grows.

| Model | Arm | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|
| claude-haiku | andal | 0.905 | 0.857 | 0.857 |
| claude-haiku | raw | 0.762 | 0.571 | 0.429 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| claude-haiku | andal | pass: 19, wrong: 2 |
| claude-haiku | raw | canned: 2, pass: 16, wrong: 3 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| claude-haiku | task_update_normalized: 4, retry:markup_without_tools: 1, reask_with_error: 1 | tool_call_recovered_from_text: 3, task_update_normalized: 2, respond_envelope_decoded: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| claude-haiku | 0 | 4 | 2 |
