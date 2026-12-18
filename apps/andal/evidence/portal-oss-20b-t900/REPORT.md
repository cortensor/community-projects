# Andal conformance bench

Tasks: approval, structured, tool_chain, tool_single. Runs per task per arm: 1.
Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.

## Pass rate

| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |
|---|---|---|---|---|---|---|---|
| portal/oss-20b | 0/4 (0%) [0%–49%] | 0/4 (0%) [0%–49%] | +0 pts | 900.45 | 900.45 | 6.0 / 4.0 | 6/24 (25%) [12%–45%] -> 13/16 (81%) [57%–93%] |

Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone does not show a difference; more runs are needed.

## Pass rate by task (raw -> andal)

| Task | portal/oss-20b |
|---|---|
| approval | 0/1 -> 0/1 |
| structured | 0/1 -> 0/1 |
| tool_chain | 0/1 -> 0/1 |
| tool_single | 0/1 -> 0/1 |

## Cost per passed task and tool trajectory

Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). Trajectory: runs whose expected tools were called in order, checked apart from the answer.

| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |
|---|---|---|---|---|---|
| portal/oss-20b | andal | 33769 | - | - | 1/3 |
| portal/oss-20b | raw | 16564 | - | - | 1/3 |

## Failure modes

| Model | Arm | Outcomes |
|---|---|---|
| portal/oss-20b | andal | invalid_output: 1, timeout: 3 |
| portal/oss-20b | raw | invalid_output: 1, timeout: 3 |

## What the gateway did

`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.

| Model | Repairs applied (andal) | Would repair (raw) |
|---|---|---|
| portal/oss-20b | retry:upstream_tool_contract: 5, forced_tool_emulated: 5, retry:network: 5, forced_tool_call_from_content: 4, retry:http_503: 1, tool_args_schema_conformed: 1 | retry:upstream_tool_contract: 11, retry:network: 5, retry:http_500: 1, retry:http_502: 1 |

### How far the repairs reach

*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.

| Model | lossless | lenient | transport |
|---|---|---|---|
| portal/oss-20b | 5 | 0 | 16 |
