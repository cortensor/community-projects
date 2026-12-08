# OpenMinion building blocks tested

ClaimLedger was built against `openminion==0.1.25`. The following SDK surfaces were exercised by the implementation and its offline SDK-boundary tests.

| Building block | ClaimLedger usage | Verification |
|---|---|---|
| `Agent` | Extraction and persistence agents | `claim_ledger/agent.py`; `tests/test_agent_sdk_boundary.py` |
| `Agent.run()` | Executes extraction and the approved persistence tool | Live artifacts and scripted SDK-boundary tests |
| Typed `output_type` | `AtomicClaim` Pydantic model | Invalid model output is rejected |
| `@tool` | Source reading, splitting, scoring, verdict construction, validation, and persistence | `claim_ledger/tools.py` |
| Tool scopes | `READ_ONLY` and idempotent flags for inspection tools | Tool declarations and tests |
| `forced_tools` | `split_claim_text` for extraction; `persist_audit` for writes | `claim_ledger/agent.py` |
| `approval_callback` | Grants only the exact approved persistence call | Approval and denial regressions |
| Durable `session_id` | Associates extraction and persistence attempts | Recorded artifacts and retry tests |
| Config and model overrides | Operator-selected `agents.json`, agent ID, and model | Live CLI paths |
| Context-managed agent | Closes each SDK agent after use | `with Agent(...)` in extraction and persistence |

## Behavioral observations

### Typed extraction is useful, but it is only the first boundary

`output_type=AtomicClaim` constrains the extraction result. ClaimLedger separately requires `claim_id == "C001"`, non-empty text, and a returned session ID. The deterministic pipeline still validates the final audit and every verdict reference.

### Approval must match the full tool invocation

Approval is granted only when the tool name is `persist_audit` and the complete argument dictionary matches the validated audit, resolved destination, and `approved=True`. A generic approval callback would allow a correct tool name with altered data. The exact-argument check is covered by SDK-boundary tests.

### Tool success and run closure are separate outcomes

A scripted provider demonstrated a closure failure after `persist_audit` had already written the correct artifact. The caller reloads the artifact and compares its complete Pydantic representation. When it matches, the write is complete even though closure failed. When the artifact is absent, the caller performs one bounded retry with a fresh session ID. Exhaustion remains a hard failure.

### Request-level session attribution required fixture care

The scripted HTTP provider did not receive a session ID in the request payload or headers during the OpenMinion 0.1.25 runs. The test fixture therefore attributes requests using the active agent session stack. This is test infrastructure, not production behavior, and prevents retry attempts from sharing stale fixture state.

### Evidence relevance needs an explicit gate

Numeric, negation, and antonym checks can fire on unrelated text. ClaimLedger requires `max(lexical_overlap, claim_coverage) >= 0.3` before a contradiction signal counts. Regression tests cover unrelated negation, relevant numeric mismatch, and relevant negation reversal.

## Not claimed

ClaimLedger does not claim to exercise `run_stream`, subagents, handoffs, scheduling, memory bundles, remote evidence tools, or every OpenMinion provider. No upstream bug report or fix PR is claimed in this submission.
