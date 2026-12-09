# What We Learned

Field notes from building MinionTriage on OpenMinion 0.1.25. Everything
below was observed in live runs; run ids and logs are in the project
history.

## 1. The runtime is a task agent, not a chat completer — design for it

Every `Agent.run` is wrapped in task scaffolding: planning phases, a
built-in toolset (file/exec/code tools), and a completion judge that
expects a `submit_output` call with `satisfied` / `next_action` /
`final_answer`. Two consequences dominated our debugging time:

- **The completion judge sometimes refuses.** Intermittently, a turn ends
  with "I could not safely update the task conditions. Please restate the
  current task and its required conditions." instead of the requested
  output. Across five full live runs, per-issue classification success
  varied run to run with no code change. Framing prompts as explicit
  tasks ("Task: … Completion condition: …") reduced but did not eliminate
  it. Our answer is architectural, not prompt-only: a retry ladder
  (same session with validation feedback → fresh session → minimal
  prompt) plus an explicit, clearly-marked fallback entry, so a run
  always completes and never silently drops an issue.
- **Scaffolding can leak into final text.** We observed final answers
  that were the scaffolding's own tool-call JSON (a `respond` call whose
  `arguments.answer` held a perfectly good summary) and answers prefixed
  with the agent name. Output sanitation is a real layer in our code
  (`_clean_highlights`), with unit tests for each observed shape.

## 2. Structured output is a contract you must restate

The facade validates replies against the Pydantic model but does not
convey the schema to the model. Our first classifications came back with
invented field names (`labels` instead of `suggested_labels`, a missing
`rationale`). Writing the schema into the instructions — field names,
types, enum values — fixed it. Budget a validation-feedback retry anyway:
models drop a field often enough that one retry pays for itself.

## 3. Don't trust the model to echo tool results

Asked to "return the fetched issues", models paraphrase and drop fields.
We capture tool results in-process (`LAST_FETCH` in `tools.py`) and treat
that as the source of truth; the model's text about the tool result is
never parsed. This also made the classify step independently testable
against fixtures.

## 4. Provider reality: free tiers shape the architecture

- Pollinations' anonymous tier allows ~1 reply / 45 s / IP (and the limit
  is per shared egress IP, so it is worse than it looks). A multi-call
  agent workflow dies mid-run with HTTP 402 unless calls are paced. We
  built a pacing proxy with retry; it works, but a full run takes
  15–25 minutes. Fine for a demo of patience, wrong for interactive use.
- Pollinations' free endpoint also caps prompts at ~16,000 characters
  (HTTP 413). Session/memory injection (point 5) can push a modest
  workflow over that cap; per-issue classification and compressed schema
  text keep prompts small.
- Gemini 2.5 Flash through our OpenAI-compatible shim runs the same
  workflow in ~90 seconds. The shim speaks the prompt-level tool protocol
  (tools rendered into the prompt, replies parsed back into native
  `tool_calls`), including repairs for the two ways models ignore the
  wrapper: bare-JSON answers and answers that are really a forced tool's
  payload.

## 5. State is sticky — isolate batch runs

The data root accumulates sessions, memory and lessons (we watched one
reach 8.7 MB) and injects them into subsequent prompts. For an
interactive assistant that's a feature; for a repeatable batch workflow
it's nondeterminism and prompt bloat. MinionTriage isolates each run in
a fresh data root by default.

## 6. Small environment traps worth knowing

- A `no_proxy` value containing bracketed IPv6 literals (e.g. `[::1]`)
  makes httpx fail with `InvalidURL: Invalid port: ':1]'`. The CLI
  sanitizes `no_proxy` before running.
- There are three independent timeout layers (provider, ingress env var,
  brain turn budget). A run that "hangs then dies at exactly 300 s" is
  the brain budget, not the provider.

## 7. Feedback for the OpenMinion team

1. **Let profiles select llmctl-registered providers.** The plugin
   mechanism registers and loads custom providers, but the runtime
   factory's hard-coded `SUPPORTED_PROVIDERS` allow-list makes them
   unselectable from a profile. This was the single biggest blocker we
   hit; our shim exists only because of it.
2. **Send the output schema with structured-output requests** (or
   document prominently that instructions must restate it).
3. **Surface judge refusals as a typed error**, not as final-answer text,
   so callers can retry programmatically instead of string-matching.
4. Consider a "stateless run" option on the facade for batch workflows,
   instead of requiring data-root isolation by hand.
