# Agent vs golden agreement

Issues with both an agent and a golden matrix result: **4**.

- Exact verdict agreement: **4/4 (100%)**
- `first_fixed_in` consistent (same version, or one inside the other's range), where both sides found a fix: **4/4 (100%)**; exact: 4/4 (100%)

## Verdict or fixed-in differs

None.

## What each side did (agent rows, golden columns)

`CHECK_RAN` = a check exists and ran in the matrix; other values are typed refusals or skips.

| agent \ golden | CHECK_RAN | NEEDS_SERVICE |
|---|---|---|
| CANNOT_REPRODUCE | 2 |  |
| CHECK_RAN | 4 |  |
| NO_RUNNABLE_REPRO | 1 | 1 |

## Extractor usage (all logged extractions, any model)

8 extractions: 93 LLM calls, 345883 input + 19958 output tokens, 16 tool calls (0 errors), 6 read_fix calls, 40.3 model-minutes.
