# Verdict — mlx-community/Qwen3-14B-4bit (qwen3-14b)

| Row | Rating | Reason | Upstream |
|---|---|---|---|
| single tool call | GO | Card #1 shows 5/5 (94.0 s) for stock SDK, no stock failures, and no known issues matched. | — |
| two-step tool chain | GO | Card #2 shows 5/5 (62.5 s) for stock SDK, no stock failures, and no known issues matched. | — |
| structured output | CAUTION | Card #3 shows 2/5 (39.3 s) for stock SDK, stock failures (sdk-path 3), and matches known issue #1024. | #1024 |
| session resume across Agent instances | NO-GO | Card #4 shows 0/5 (145.8 s) for stock SDK, stock failures (sdk-path 5), and no known issues matched. | — |
| control for M4: both turns on one Agent instance | NO-GO | Card #5 shows 0/5 (89.8 s) for stock SDK, stock failures (sdk-path 5), and no known issues matched. | — |

The task, messages and tool schemas exceed the remaining token budget. Split the task or increase its budget before continuing.

Rows the examiner did not rate: workaround for M4: second run passes thread_id from the first result, bounded subagent delegation, permission: denied write tool must not run.

## Grounding check

Numbers in the verdict: 21. Not found in the card or the known-issue list: 0.

Examiner session: `typerating-examiner-mlx-community-qwen3-14b-4bit` · run id `5bffa377be0a4329bfa54c814112e50b`
