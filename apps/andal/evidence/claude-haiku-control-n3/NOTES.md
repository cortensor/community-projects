# Control arm: Claude Haiku 5.5 on the same bench, 3 runs per task

**Why there is a control arm.** If Andal only helps open models because they emit broken shapes, a frontier model that emits clean shapes should gain nothing. A frontier model should also *lose* nothing, which is the "no-harm" question. The `claude-haiku` alias runs Claude Haiku 5.5 through the official `anthropic` SDK. The gateway translates to and from the OpenAI format, so the agent and the bench are unchanged.

The run is 7 tasks x 3 runs x 2 arms. It used the gateway at commit `bf8c155`, which includes the fixes this control arm led to (below). Cost: about $0.10.

## Result

| | raw | andal |
|---|---|---|
| tasks passed | 16/21 (76%) [55%–89%] | **19/21 (90%) [71%–97%]** |
| pass^1 / pass^2 / pass^3 | 0.76 / 0.57 / 0.43 | **0.90 / 0.86 / 0.86** |
| upstream calls answered HTTP 200 | all | all |

The intervals overlap, so the task-level gain is not significant at N=3. The consistency gain (pass^3: 0.43 → 0.86) is larger than the pass^1 gain. That is the pattern expected when a repair removes an intermittent failure.

## No-harm check

On a model that rarely needs it, a reliability layer must not cost anything.

| Guardrail | Result |
|---|---|
| Failed andal-arm turns caused by a repair | **0**. Both andal failures are the freshness veto (openminion#726), which the runtime applies to the final answer (`EXPLAIN.md`). One of the two turns also contains a `task_update_normalized` repair. That repair let the tool run, and the verifier vetoed the answer afterwards |
| Repairs applied in the andal arm | 4 `task_update_normalized` (the openminion#927 fix) and 1 re-ask for tool markup in a step that offers no tools. Nothing else |
| Per-call latency, HTTP 200 calls | p50 1546 ms raw vs 1593 ms andal (+3%); p95 3812 vs 3797 ms |
| Upstream errors | none in either arm |

## Why each failed turn failed (`EXPLAIN.md`, from `andal explain`)

| Cause | raw | andal |
|---|---|---|
| `task_update` rejected because of `question_quote` (openminion#927) | 2 | 0 |
| freshness verifier veto on "What is the status of order A-104?" (openminion#726) | 2 | 2 |
| tool-call markup in a subagent step that offers no tools | 1 | 0 |

## The question_quote fix, isolated (`typed_args-6runs/`)

Before the full run, `typed_args` ran 6 times per arm with the fix in place:

- **raw:** 3/6 passed. All 3 failures were "Please restate the current task".
- **andal:** 6/6 passed.
- **The match is exact:** the 3 raw failures are the 3 turns in which the gateway detected the repair (`would_repair: task_update_normalized`). The 3 raw passes had no such detection.

In each of these turns the model filled the optional `question_quote` field although no clarification question was pending. OpenMinion's own validator (`apply_condition_delta`) rejects that whole update with *"Answer context must match the pending clarification question"*, so the correct tool call never runs.

Andal drops a `question_quote` that the conversation never asked. OpenMinion's validator then accepts the update. This is checked against OpenMinion itself in `tests/test_repairs.py::test_question_quote_never_asked_is_dropped_and_openminion_then_accepts_it`. It is a lenient repair, so `strict: true` turns it off.

## What this run does not show

- **Significance at N=3.** The intervals overlap.
- **Byte-level replay.** These traces are not committed: Claude goes through the SDK, not the OpenAI-compatible transport that replay intercepts. The ledger and the per-turn rows are committed, and the ledger is anchored.
- **Trust-gate calls in the ledger.** `ledger.jsonl` also holds the 12 trust-gate validator calls of `evidence/trust-gate-haiku/`. They ran against the same gateway at the same time.
