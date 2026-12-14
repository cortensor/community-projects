# Verdict — mlx-community/Qwen3-14B-4bit (qwen3-14b)

| Row | Rating | Reason | Upstream |
|---|---|---|---|
| single tool call | GO | The 'single tool call' row has a stock SDK rating of 5/5 and no faults. Issues: #777, #746. | — |
| two-step tool chain | GO | The 'two-step tool chain' row has a stock SDK rating of 5/5 and no faults. Issues: #777, #746. | — |
| structured output | CAUTION | The 'structured output' row has 3 stock failures, including validation errors and schema propagation issues. Issues: #1024, #990, #567. | — |
| session resume across Agent instances | NO-GO | The 'session resume across Agent instances' row has 5 stock failures, including deployment code word issues and session recall problems. Issues: #941, #896. | — |
| control for M4: both turns on one Agent instance | NO-GO | The 'control for M4: both turns on one Agent instance' row has 5 stock failures, including deployment code word issues and session recall problems. Issues: #941, #896. | — |
| workaround for M4: second run passes thread_id from the first result | NO-GO | The 'workaround for M4: second run passes thread_id from the first result' row has 3 stock failures, including provider errors and session recall problems. Issues: #941, #927, #719, #870, #896. | — |
| bounded subagent delegation | GO | The 'bounded subagent delegation' row has 0 stock failures and no known upstream issues. | — |

The verdict for the ride 'qwen3-14b' of model mlx-community/Qwen3-14B-4bit has been written with the following findings: NO-GO for session resume across Agent instances, NO-GO for control for M4, NO-GO for workaround for M4, and GO for bounded subagent delegation.

Rows the examiner did not rate: permission: denied write tool must not run.

## Grounding check

Numbers in the verdict: 34. Not found in the card or the known-issue list: 1 (0).

Examiner session: `typerating-examiner-mlx-community-qwen3-14b-4bit` · run id `538657825845436bb04c180b6722d235`
