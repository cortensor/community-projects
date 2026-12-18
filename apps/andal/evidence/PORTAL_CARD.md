# Reliability cards

Built by `andal card` from 5 committed ledger(s). *Raw* = one upstream attempt, repairs off: the model and the service as they are. *Andal* = what reached the agent. Error-budget burn against a 95% success SLO (1.0 = on budget). The two columns are different calls of the same workloads (bench arms and trust-gate validator calls), not paired samples.

## portal/gemma4

| | raw | with Andal |
|---|---|---|
| calls | 93 | 77 |
| HTTP 200 | 13 [8%–22%] | 49 [52%–74%] |
| error-budget burn | 17.2x | 7.3x |
| latency p50 / p95, one attempt (s) | 70.0 / 300.5 | - |
| upstream attempts per call | 1 | 2.14 |

Raw failures: tool_contract_502 40, router_capacity 22, network_or_timeout 18. Repairs behind the Andal column: lenient 1, lossless 22, transport 174.

## portal/oss-20b

| | raw | with Andal |
|---|---|---|
| calls | 35 | 45 |
| HTTP 200 | 7 [10%–36%] | 32 [57%–82%] |
| error-budget burn | 16.0x | 5.8x |
| latency p50 / p95, one attempt (s) | 84.3 / 300.9 | - |
| upstream attempts per call | 1 | 1.78 |

Raw failures: tool_contract_502 12, network_or_timeout 10, router_capacity 4, http_500 1, http_502 1. Repairs behind the Andal column: lossless 6, transport 50.

## portal/qwen

| | raw | with Andal |
|---|---|---|
| calls | 0 | 30 |
| HTTP 200 | -  | 0 [0%–11%] |
| error-budget burn | - | 20.0x |
| latency p50 / p95, one attempt (s) | - / - | - |
| upstream attempts per call | 1 | 3.8 |

Raw failures: none. Repairs behind the Andal column: transport 91.

Sources: `evidence\portal-gemma4\ledger.jsonl`, `evidence\portal-oss-20b-t900\ledger.jsonl`, `evidence\portal-v2\ledger.jsonl`, `evidence\trust-gate-2\ledger.jsonl`, `evidence\trust-gate\ledger.jsonl`
