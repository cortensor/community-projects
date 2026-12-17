# Evidence from the incoming PoCs

| Surviving artifact | Provenance and result |
|---|---|
| [First failure](run-20261204T130856Z-validation-failed.json), [second failure](run-20261204T131815Z-validation-failed.json) | Earlier OpenMinion agent. Two archived terminal `AgentOutputValidationError` outcomes attributed to local Qwen 2.5 3B in the original notes. The JSON files contain timestamps and errors. The historical SDK session database was absent from the handoff. |
| [Tool-only example](tool-level-example.json) | A direct December 4 API tool call that recorded a 20,000-unit Base USDC quote. Its label identifies the direct invocation. |
| [Echo attempt](echo-attempt.txt) | The second PoC's echo-provider test. The reply repeats the prompt and fails schema validation. |
| Third historical Qwen failure | The original notes describe a third attempt. No surviving JSON or session row substantiates it in this handoff. |

`SHA256SUMS` records the hashes of the copied files. See [FEEDBACK.md](../../FEEDBACK.md) for the reconciled findings and the current implementation.
