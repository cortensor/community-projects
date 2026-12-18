# Building Blocks Tested

OpenMinion **0.1.27**, Python 3.11.14, local Ollama `qwen2.5:3b`, macOS.
The recorded run is in [demo/evidence/run.json](demo/evidence/run.json).

## Used and load-bearing

| Block | Where it runs | What happened |
| --- | --- | --- |
| Agent execution | [agent.py](src/two_b_sieve/agent.py) `ask_for_proposals`, `run_commit_turn` | `with Agent(...)` opened and closed a runtime for each bounded batch. A review turn and an approval turn completed. |
| Typed output | `output_type=ProposalBatch` | Accepted when the prompt gave the exact schema and `reason`/`portal_invoice` had safe defaults. The model did not always return every row; see below. |
| Tools | `@tool(min_scope="WRITE_SAFE", idempotent=False)` `commit_reviewed_matches` | The agent called it with the batch id. The tool call is visible in the session timeline. |
| Forced tools | `forced_tools=["commit_reviewed_matches"]` | Forced the write turn. It worked once the decision turn was split from the write turn. |
| Permissions / approval | `approval_callback(tool_name, args, approval_id)` | The callback received the exact tool and batch args. With `--approval allow` it allowed once; with no callback OpenMinion ended the turn with `policy_confirmation_prompt`. |
| Sessions | `session_id="2bsieve-102026-memory"` | Review and commit turns shared one durable session. `openminion sessions timeline` showed tool rows. |
| Diagnostics | `AgentRunResult.stats`, `openminion doctor --json`, session commands | Stats recorded 20 LLM calls, 1 tool call and 296.8 s total for the recorded run. Doctor found the local config; a fresh identity bundle was not configured. |
| Error path | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` in `agent.py` | Handled in code. The invalid-output retry was exercised. A live provider outage was not fault-injected. |

## What worked

- The tool boundary is real. The model supplied a batch id, not invoice values.
- Approval is in the runtime, not only in the prompt. The callback, the pending batch and the write are separate steps.
- `AgentRunResult.stats` is suitable for an audit line (LLM calls, tool calls, duration).
- `openminion sessions timeline <id> --json` is a useful, payload-light evidence surface and showed the write tool as `reported ok`.

## What did not work cleanly

### 1. A 3B model drops rows in a multi-row typed-output prompt

With all eight exception rows in one `output_type=ProposalBatch` prompt,
qwen2.5:3b returned a one-row `proposals` array. The SDK correctly raised
`AgentOutputValidationError` when a required field was missing, but a shorter
valid array was accepted. Chunking the work to at most two rows per call and
retrying omitted rows one at a time closed the gap. The final run still needed
a retry: the call for rows 35–36 returned only row 35, and row 36 was fetched
in a separate call. That sequence is visible in
`demo/evidence/run.json → agent.run.calls`.

The application now refuses to commit reviewed matches if any candidate row is
still omitted after retries. That is an application-level guardrail; it is not
a change to OpenMinion.

### 2. `forced_tools` and `output_type` in one turn

A helper turn that forced a tool and also requested typed output ended in
conversational text on the local 3B model instead of the JSON schema. Splitting
the decision turn (typed output, no tools) from the write turn (one tool,
forced) was reliable. This is a useful pattern to document for small local
models.

### 3. The run result does not expose the concrete model tag

The measured `AgentRunResult` metadata gave `provider="ollama"` and
`model="brain-orchestrator"`; it did not contain the concrete `qwen2.5:3b`
tag. The report exposes the two measured fields separately from the
operator-supplied label `--model-label`. A `run_manifest` or typed provider
identity would let an audit log avoid relying on a note written by the operator.

### 4. Known session reporting issue observed

`openminion sessions list` reports message count as `turns`; the session used
during development reported 98 turns after the repeated model batches. This is
the open upstream report
[openminion#1198](https://github.com/openminion/openminion/issues/1198), not a
new finding. It is a reminder not to use that field as a model-turn count.

## Not used

- OpenMinion **memory** was not used. The prior-month aliases are a checked-in
  JSON file; this keeps the ablation deterministic and avoids implying that
  `MemoryBundle` or the memory service was tested.
- **Skills**, **tasks**, **delegation**, **subagents**, **MCP**, **Portal**, and
  **Gemma 4** were not used. Portal access was not assumed.
- The fixture is synthetic, so this is a product and SDK test rather than a
  benchmark on real taxpayer data.

## Reproduce the checks

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m two_b_sieve analyze
.venv/bin/openminion --no-progress sessions list --json
.venv/bin/openminion --no-progress sessions timeline 2bsieve-102026-memory --json
.venv/bin/openminion --no-progress doctor --json
```

Expected deterministic result: 32 exact matches, 8 exceptions, 3 GSTR-2B
documents with no close purchase candidate, 28 tests passing.
