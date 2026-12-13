# What we learned

Feedback from building a small agent on OpenMinion 0.1.26, in the order we hit it.

## 1. Context budget decides whether tools work at all, and it fails silently

On a machine with 1.9 GB of RAM and one core, we ran llama3.2:1b and
qwen2.5:0.5b through Ollama at several context sizes:

| Context | Result |
| --- | --- |
| 2048 | No tool call is ever made. The model answers from the instruction alone and invents commit messages. One run returned a policy refusal instead. |
| 3072 | The tool call fires, then the model server is killed for memory. |
| 4096 | The tool call fires and the run completes the first step, then exceeds the 90 second turn budget. |
| 8192 | Immediate provider error. |

The 2048 row is the one that matters. Nothing in the output says the tools were
dropped; the agent simply answers confidently without them. A warning when the
prompt plus tool schemas approach the model's context window would save a lot of
debugging, and a `--verbose` line reporting the estimated prompt tokens would
make the failure obvious.

## 2. Scope names should be validated where they are written

`min_scope="WRITE"` is accepted by the decorator and fails at run time with
`RUNTIME_ERROR: 'WRITE'`. Validation at decoration time, listing the valid
scopes, would turn a confusing run-time state machine error into a one-line fix.

## 3. The turn timeout belongs on the Agent, not only on each run

`Agent(...)` has no timeout parameter; it is passed to `run(timeout_seconds=...)`.
For a long-lived agent the default belongs in one place. On a small machine the
90 second default is the difference between a demo and a timeout.

## 4. The approval contract is the best part of the SDK

Passing a callback and getting `(tool_name, args, approval_id)` is exactly what a
small tool needs, and the denial path is clean and final. We did not have to
write any policy code ourselves.

## 5. The doctor warning is worth acting on

`openminion doctor` flags untrusted external content without boundary wrappers.
An agent that summarises commit messages reads text written by other people. For
this project the risk is low, but the warning is correct and we left it visible
in the run.

## What we would do next

- Add a diff-reading tool behind the same approval gate, so the note can describe
  what changed rather than what the commit subject claimed.
- Try Portal and Gemma4 on the hosted path once access is available; both were
  optional for this round and we did not have access.
