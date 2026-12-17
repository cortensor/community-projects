# What We Learned

Notes for the OpenMinion team, from building one small agent end to end
on SDK 0.1.25 (9 Dec 2026).

## 1. The setup preset id and the runtime provider id disagree

`openminion setup --list-providers` offers `custom-openai-compatible`,
and `openminion setup --provider custom-openai-compatible --base-url ...
--model ...` accepts it — but putting that id in `agents.json` fails at
runtime with "Unknown provider 'custom-openai-compatible'". The working
pattern is provider `"openai"` plus a `base_url` override, which is only
visible by copying the MiniMax example. One of these should change: either
accept the preset id as a runtime provider id, or have setup write the
`openai` + `base_url` form into the config it generates.

## 2. A keyless demo path matters more than it looks

The `echo` demo provider proves plumbing but no model behaviour, so the
first real run needs a key. A documented free, keyless default (or a
built-in "try it free" endpoint) would let a new builder verify the whole
loop before creating any account. The free endpoint we used works from
curl but was denied by our egress proxy for the SDK's httpx client, which
is an environment issue, not an SDK bug — but it shows how fragile the
first-run experience is when it depends on network policy.

## 3. Slow free endpoints need generous, visible timeouts

The free endpoint's first request took ~20 s (cold start) and ~5 s warm.
The default provider timeout is easy to miss in the config; a note in
`setup --list-providers` output (or a warning when a first request is
slow) would save a debugging round.

## 4. `tool_call_strategy: "hybrid"` should be the documented default
   for small open models

Small open models (gpt-oss-20b here) expose native tool calls, but not
always reliably. Hybrid (native + text fallback) is the safe default for
a first agent; the docs only show it inside one example config instead of
calling it out in Getting Started.

## 5. A user tool name can silently collide with a built-in model-tool id

Our first search tool was named `web_search`. The SDK's built-in
model-tool catalog contains `web.search`, and the tool-name
canonicalizer normalizes both to the same id — so when the model
returned a `web.search` call, the resolver mapped it to the built-in
id, not to our tool, and the adaptive loop rejected it with
"act_loop_adaptive does not expose tool 'web.search' in the current
loop. Activate it before use." Renaming the tools to `search_web` /
`fetch_url` (no built-in collision) fixes it. The SDK should warn at
`Agent` construction when a user tool name normalizes to a built-in
model-tool id, or the loop should fall back to the user tool when the
canonical id is not among the exposed tools.

## 6. Search is a missing built-in

A research agent needs web search, but the SDK ships no keyless search
tool, so every builder re-implements scraping against a search engine
that may bot-block their IP (DuckDuckGo did for us; Bing worked). A
built-in search tool with a swappable backend — or a documented
recommended one — would remove a whole class of first-agent failures.

## 7. The freshness verifier needs dated tool evidence, and nothing
   tells the builder that

`verify_freshness_answer` requires the *tool outputs* (not the answer
text) to contain a dated-evidence key such as `retrieved_at`,
`published_at`, or `date`. A tool that returns plain text can never
satisfy it, so a finance/current-events brief is refused with "Missing
exact-date evidence" even when the searches succeeded and the answer is
well grounded. The failure message does not say what evidence is
missing or where it must live. Either the verifier should also accept
dates inside the answer text, or the docs should show the
`{"data": ..., "retrieved_at": ...}` tool-return shape as the
recommended pattern for current-events agents.

## 8. The closure judge cannot handle a structured final answer

When the agent's final answer is a JSON object (the natural shape for
`output_type=<pydantic model>`), the closure judge copies it into its
`final_answer` field, which `ClosureJudgment` types as `string | null`.
Validation fails (`string_type` on `final_answer`), the judge is
reported unavailable, and the whole turn is marked unverified — even
though the work completed and the judge itself said `satisfied: true`
in spirit. The judge should stringify a structured final answer (or
accept `any`), and the "closure judgment unavailable" message should
say whether the judge failed to run, failed validation, or was rate
limited. We worked around it by having the agent answer in Markdown
prose and parsing it back into the schema in app code.

## 9. The entry task-context check is brittle with small models

The tool-calling contract asks the model to attach exactly one
`task_update` to its entry tool call, and the entry validator is
strict: `expected_revision` must match the seeded revision,
`user_quote` must be a verbatim substring of the user input, a `start`
operation needs an `objective` and no existing task. A small model
gets one of those details wrong in roughly 1 of 3 turns, and the
whole turn dies with "I could not safely update the task conditions"
before any work happens. A lenient mode — e.g. treat a malformed
`task_update` as absent and keep the verbatim-seeded context, the way
a malformed tool call is already retried — would make the first-run
experience far more robust. There is currently no config flag to
disable or relax this check.
