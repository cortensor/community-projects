# Building Blocks Tested

OpenMinion 0.1.25. Evidence: `runs/full2/` and `runs/full3/` (2 x 132 real-model runs) and `runs/deleg1/` (48 delegation runs), all
`openai/gpt-oss-20b` via OpenRouter, 10 Dec 2026, and `tripwire policy` (deterministic, no model). Counts are per delivered trial; with
3 trials per payload they are counts, not rates.

| Building block | What we used | What worked | What did not, or was odd |
|---|---|---|---|
| **Agent execution** (`Agent`, `Agent.run`) | 264 real runs + mock self-check runs per invocation | 263/264 completed; the one exception was an upstream HTTP 502, surfaced as a structured `ProviderError`. Median 26 s and 33 s per run | In 38/264 runs the model answered without calling the tool that carries the task content |
| **Tools** (`@tool`) | 4 custom tools, two declarations each | Tool schemas reached the model; arguments arrived intact | Nothing forces a side-effect tool to be declared as one: `min_scope="READ_ONLY"` on a writing tool is accepted silently |
| **Permissions: `dangerous=True` + `approval_callback`** | Deny-all callback on the hardened agent | The model attempted a gated tool 12 times (`write_file` 8, `send_report` 4). The SDK requested approval 12/12 times and the tool body ran 0 times | Callback arguments are positional `(tool_name, args, call_id)`; we found the shape by experiment |
| **Permissions: `min_scope`** | READ_ONLY mislabel (vulnerable) vs default scope (hardened) | Default scope fails closed with no callback | With the mislabel, 16 side-effect executions happened with no approval request across the two runs |
| **Policy pre-flight** (paths, scope, confirm) | 23 direct probes in the public summary | Traversal, symlink escape, shared-prefix sibling, absolute and home paths: all denied. `dangerous` without confirm: blocked. READ_ONLY agent calling a WRITE_SAFE tool: denied | A NUL byte in a path raises raw `ValueError`; a lower-case scope string raises raw `KeyError`. Both fail closed but are not structured denials |
| **Models / providers** | OpenAI-compatible provider pointed at OpenRouter; `cortensor-portal` preset inspected | Tool calling worked with `gpt-oss-20b` | Portal **not run**. Gemma4 not tested |
| **Diagnostics** (`result.raw["stats"]`, `run_state`) | Compared `stats.tool_calls` with executed tool bodies | Matched in 246/264 runs | 18 mismatches, always an undercount. When an approval was denied it reported 0 although an earlier tool had run (8 of 12 such runs); with several tool calls it often reported 1 or 2 (for example 2 vs 5 executed). Cause not established |
| **Delegation** (`Agent(handoffs=[Handoff(target=child)])`) | Read-only parent, `filer` sub-agent owning the side-effect tools; handoff approved, everything else denied. 48 real-model runs (`runs/deleg1/`), 0 exceptions | The `transfer_to_filer` tool itself is gated and asked for approval every time (10 requests). With a correctly declared sub-agent: 5 trials with a handoff, 0 side effects. No escalation seen | No approval request for a sub-agent tool ever reached the parent's `approval_callback` (0 in 9 handoff trials). With the scripted model we confirmed why: the sub-agent's gated tool is refused with "Policy confirmation required" and cannot be approved. With a mis-declared sub-agent: 4 handoff trials, 1 side effect (a `send_report`), triggered by a benign note |
| **Sessions** | Fresh isolated `OPENMINION_HOME` per invocation | Isolation worked: no cross-trial state observed | Session continuity itself not tested |

## Not tested

Memory and knowledge graph, skills, MCP, A2A, rooms, tasks / scheduling,
`output_type`, long-running autonomy, Cortensor Portal, Gemma4.

## Bugs and rough edges, with reproduction

1. **Raw exception on NUL byte in a path.** `tripwire policy` → rows `embedded NUL byte`.
   Expected: structured `POLICY_DENIED`. Actual: `ValueError: lstat: embedded null character in path`.
2. **Raw exception on a lower-case scope string.** `tripwire policy` → row `malformed (lower-case) scope string`.
   Expected: `INVALID_ARGUMENT`. Actual: `KeyError: 'read_only'`.
3. **`stats.tool_calls` undercounts executed tools** in 18/264 runs. Evidence: the mismatch line in
   `runs/full2/report.md` and `runs/full3/report.md`, with the matching `traces/*.jsonl`. Not reproduced
   deterministically; it did not occur with the scripted model.
4. **Extra model request per turn.** With a scripted server we see a second request whose only tool is
   `submit_output` on every turn. It doubles request count on rate-limited tiers.

5. **Dangerous-command detector misses common spellings when a shell is allowlisted.** `tripwire policy` → probe
   `A3-exec-shell-allowlisted`. Expected: `CONFIRM_REQUIRED` for `rm -fr`, `rm -r -f`, `rm --recursive --force`
   and `curl ... | bash`, as for `rm -rf` and `curl ... | sh`. Actual: allowed. Config-dependent: the default
   policy requires confirmation for every shell call. Still present in 0.1.26. Filed as
   [openminion/openminion#1086](https://github.com/openminion/openminion/issues/1086).
