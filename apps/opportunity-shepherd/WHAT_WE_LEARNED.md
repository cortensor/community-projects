# What We Learned

## 1. Explicit `thread_id` is the practical memory boundary

Across separate processes, the same `session_id` alone did not reliably continue the same conversation thread. Persisting `result.thread_id` and passing it back on the next process run did work. A small continuity probe confirmed that the second process recalled the baseline facts. This overlaps with upstream issue `openminion/openminion#941`.

**DX improvement:** expose a small `Agent.resume_latest(session_id)` helper or make the documentation example impossible to miss.

## 2. Tool turns can have real side effects even when the final act-lane text fails

During early testing, a tool turn selected and executed tools but ended with:

```text
openminion: [act] closure judgment unavailable; turn marked unverified and stopped.
```

The runtime event was `brain.closure_gate.failed` with `judge memory use references unavailable memory`. This is the behavior described in upstream issue `openminion/openminion#1119`: model-written `memory_use_refs` can reference memory unavailable to the closure judge. In `src/openminion/modules/brain/execution/runtime/closure/evaluator.py`, `_validate_closure_memory_use_refs` raises instead of dropping invalid refs.

**Actionable feedback:** for alpha workflows, tool side effects need an explicit execution receipt independent of the judge-written final answer. Otherwise applications cannot tell whether a write happened without reading external state.

## 3. Small local models need exact structured-output spelling examples

`output_type=ShepherdReport` worked, but `qwen2.5:7b` sometimes emitted camelCase keys such as `humanApprovalRequired` despite prose instructions saying snake_case. Some console-channel replies also carry an `openminion:` prefix, a rough edge tracked in upstream issue `openminion/openminion#567`. Adding a literal JSON skeleton helped but did not fully eliminate casing drift, so the application schema now accepts camelCase aliases as well as the canonical snake_case names; deterministic arrays are reattached by application code after validation.

**DX improvement:** when `output_type` is a Pydantic model, inject the exact field names/types into the provider-facing instruction automatically rather than depending on prompt wording.

## 4. The freshness verifier can rewrite local formatting tasks into canned refusals

The typed formatter sometimes returned this instead of JSON:

```text
I couldn't provide a grounded current finance answer because Missing live-data evidence for a freshness-sensitive answer.; Missing exact-date evidence for an exact-date freshness answer.
```

The request was not a finance question; it was a deterministic local JSON formatting task that happened to contain bounty rewards and deadlines. This is the same class of failure as upstream issue `openminion/openminion#726`. Adding explicit "deterministic local formatting; no live external data" wording reduced the trigger, and the application keeps a deterministic fallback rather than corrupting state.

**DX improvement:** freshness obligations should not override `output_type` formatting turns unless the user actually asks for external current facts; at minimum, expose an SDK-level freshness opt-out for local transformation tasks.

## 5. `approval_callback` arity is easy to get wrong

Low-level runtime paths call approval callbacks with policy facts, while the public `Agent` wrapper adapts the callback in `src/openminion/api/agent.py`. A variadic callback was the robust application-side choice during alpha testing.

**DX improvement:** publish one exact public callback signature in the SDK docs and type it as a `Protocol` so static checking catches mismatches.

## 6. Forced write tools are useful, but should be separated from evidence gathering

Forcing the read-only tools made evidence collection predictable. Forcing `queue_human_action` in the same turn would have queued weak or premature actions. A separate action stage, after memory analysis, produced a better action draft and made the approval audit easier to understand.

## 7. The model should interpret evidence, not manufacture it

The most reliable design was deterministic feed normalization and diffing around the model. The agent adds value by remembering context, prioritizing opportunities, and drafting actions. It should not be trusted to invent or recompute the diff.

## 8. Persistent memory and worker isolation are different requirements

The continuity analyst needs an explicit persisted `thread_id`; the evidence/action/formatter workers do not. In one alpha run, reusing a settled evidence worker session led to a `terminal_parent` respond-mode turn that returned a task-condition clarification without executing the forced read tools. The application now gives those workers fresh per-scan session ids while preserving only the intended memory thread.

**DX improvement:** document whether `forced_tools` are guaranteed on resumed/terminal-parent turns, and expose a simple way to create ephemeral worker sessions separate from long-lived memory sessions.

## 9. The hidden `task_update` sidecar is a major small-model reliability boundary

Several forced-tool turns returned this ordinary-looking answer without executing the tool:

```text
I could not safely update the task conditions. Please restate the current task and its required conditions.
```

Source inspection showed the cause in `openminion/modules/brain/loop/context/task_entry.py`: the entry response must carry a schema-valid model-authored `task_update`, or the turn is converted into a clarify response. Small local models often omit required objective fields or fail to copy `user_quote` verbatim. This matches upstream issues `openminion/openminion#719`, `#870`, and `#895`. A probe improved after the instructions explicitly said to use `operation=start`, `expected_revision=0`, a concise objective, and a verbatim `user_quote`, but that is a prompt-level mitigation rather than a fix.

**DX improvement:** expose the deflection as a typed API result/error, retry entry validation once, or fall back to the verbatim first-task objective when the sidecar was optional. Programmatic callers should not need to string-match a canned clarification to know that no tool ran.
