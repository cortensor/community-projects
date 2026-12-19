# Andal conformance bench

Tasks: tool_single. Runs per task per arm: 1.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| portal/oss-20b | 0/1 (0%) [0%–79%] | 0/1 (0%) [0%–79%] | +0 pts | 1801.9 | 1801.9 | 11.0 / 2.0 | 1/11 (9%) [2%–38%] -> 1/2 (50%) [10%–90%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | portal/oss-20b |
|---|---|
| tool_single | 0/1 -> 0/1 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| portal/oss-20b | andal | 2054 | - | - | 0/1 |
| portal/oss-20b | raw | 3138 | - | - | 1/1 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| portal/oss-20b | andal | timeout: 1 |
| portal/oss-20b | raw | timeout: 1 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| portal/oss-20b | retry:upstream_tool_contract: 2, retry:network: 2, failover:portal/qwen: 2, retry:http_503: 2, forced_tool_emulated: 1, forced_tool_call_from_content: 1, failover:portal/gemma4: 1, failover:portal/oss-20b: 1 | retry:network: 5, retry:http_503: 4, retry:upstream_tool_contract: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| portal/oss-20b | 1 | 0 | 11 |
