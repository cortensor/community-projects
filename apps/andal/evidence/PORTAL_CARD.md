# Reliability cards

Built by `andal card` from 4 committed ledger(s). *Raw* = one upstream attempt, repairs off: the model and the service as they are. *Andal* = what reached the agent. Error-budget burn against a 95% success SLO (1.0 = on budget). The two columns are different calls of the same workloads (bench arms and trust-gate validator calls), not paired samples.

## portal/gemma4

| | raw | with Andal |
|---|---|---|
| calls | 27 | 27 |
| HTTP 200 | 2 [2%–23%] | 22 [63%–92%] |
| error-budget burn | 18.5x | 3.7x |
| latency p50 / p95, one attempt (s) | 67.8 / 300.0 | - |
| upstream attempts per call | 1 | 2.41 |

Raw failures: router_capacity 11, tool_contract_502 10, network_or_timeout 4. Repairs behind the Andal column: lossless 7, transport 54.

## portal/oss-20b

| | raw | with Andal |
|---|---|---|
| calls | 35 | 33 |
| HTTP 200 | 7 [10%–36%] | 25 [59%–87%] |
| error-budget burn | 16.0x | 4.8x |
| latency p50 / p95, one attempt (s) | 84.3 / 300.9 | - |
| upstream attempts per call | 1 | 2.03 |

Raw failures: tool_contract_502 12, network_or_timeout 10, router_capacity 4, http_500 1, http_502 1. Repairs behind the Andal column: lossless 6, transport 44.

## portal/qwen

| | raw | with Andal |
|---|---|---|
| calls | 0 | 18 |
| HTTP 200 | -  | 0 [0%–18%] |
| error-budget burn | - | 20.0x |
| latency p50 / p95, one attempt (s) | - / - | - |
| upstream attempts per call | 1 | 4.56 |

Raw failures: none. Repairs behind the Andal column: transport 64.

Sources: `evidence\portal-oss-20b-t900\ledger.jsonl`, `evidence\portal-v2\ledger.jsonl`, `evidence\portal-gemma4\ledger.jsonl`, `evidence\trust-gate\ledger.jsonl`
