# What we learned

Written after building `cassette` and `opsbrief` against openminion 0.1.25 for a week of nights
on a 4-core / 3.8 GB CPU-only box with a local 0.6B model. Feedback is ordered by how much it
would have saved us.

## 1. Make agent runs reproducible, or nobody can test them

The runtime writes `run_id`, `request_id`, 64-hex capture ids, `current_datetime` and an
`Active state` blob into its own system prompts. This is fine for a chat UI and fatal for
testing: two identical runs never produce identical requests, so prompt caching, snapshot
tests, replay and even "did my prompt change do anything?" all need a masking layer first.

Suggestion: a documented `reproducible_prompts: true` mode (or a `--no-session-stamps` flag on
`run`) that keeps ids in the envelope but out of the prompt text, plus a helper that returns the
"developer-controlled" projection of a request. We had to write ours
(`cassette/store.py::request_projection`) and document which differences are real.

## 2. Let the timeout be visible, and make it configurable per model class

`Agent.run()` defaults to 90 s with no hint in the error that a timeout parameter exists. Local
models are 5–10× slower per turn than hosted ones; a builder's first experience is
`TurnTimeoutError`. Expose the default in the message ("timed out after 90s; pass
timeout_seconds=..."), and consider a provider-level `expected_turn_seconds` that sets it.

## 3. Reconcile the structured-output contract with the final-answer phase

Two system prompts disagreed about what the last reply must look like (`output_type` schema vs
"concise user-facing final_answer"). The model followed the later one and validation failed
after the work was done. Suggestion: when `output_type` is set, the final-answer phase should
ask for the schema itself, and `AgentOutputValidationError` should carry a repair hint or a
retry-with-schema option rather than only the raw text.

## 4. Document the fallback tool-call envelope

The fallback strategy emits `<tool_call>{...}</tool_call>` **and** bare concatenated JSON
objects depending on the model. Both work, but tools that read model output need to know. A
one-line note in the provider docs ("fallback content may contain several JSON documents") plus
a public parse helper would save an hour.

## 5. Turn cost is worth exposing

`run` prints the answer; it does not print how many model calls the turn made. For local models
the count matters more than the tokens: a simple question costs 3 calls, the tool-using agent
costs 8, and a failed turn can cost 12 as it retries. `meta.json` from `cassette` (calls, seconds,
output hash) is the artefact we wished the runtime produced by itself.

## 6. Small models surprise you in both directions

Qwen3-0.6B called tools with valid JSON and reasoned about alert severity from log lines, but it
also parroted the final-answer instruction back as its answer. Multi-phase runtimes amplify this:
every extra phase is another chance for a small model to lose the plot, and another ~10 s of CPU
time. A "two-phase" mode (decide → final) would make small local models practical, which matters
for anyone running the stack offline.

## 7. What we would build next

* `cassette replay --strict` in CI for the agent, with the cassette committed next to the code.
* A heat map of which requests drift most often across a week of edits (we already have the keys).
* Cassette diffing across SDK versions: replay an old cassette on a new runtime and list the
  requests whose prompts the runtime changed — a cheap upgrade-regression test for OpenMinion
  itself.
