# Findings on OpenMinion 0.1.24, re-checked on 0.1.25 (Building Blocks Tested)

## Status on 0.1.25 (re-checked 2026-12-11)

| # | finding | on 0.1.25 | how checked |
|---|---|---|---|
| 1 | callback errors hidden | still reproduces: `State machine error: RUNTIME_ERROR: <lambda>() takes 1 positional argument but 3 were given` as a normal reply | `examples/recheck_findings.py` |
| 2 | `output_type` schema not sent | still reproduces: `api/agent.py` uses `output_type` only to parse the reply | source |
| 3 | `default:` prefix | still reproduces: `'default: OK.'` | `examples/recheck_findings.py` |
| 4 | large default prompt on free tiers | not re-checked (needs a Groq key) | |
| 5 | provider errors looked like output | not re-checked | |
| 6 | stale Groq model in `--list-providers` | not re-checked (needs a Groq key) | |
| 7 | canned reply as completed run (#870) | not re-run; #870 still open | |
| 8 | 503 is a generic `PROVIDER_ERROR` | still reproduces: only `RATE_LIMITED` and `TIMEOUT` are classified (`providers/diagnostics.py`) | source |
| 9 | JSON format in instructions skips tools | not re-run | |
| 10 | follow-ups need `thread_id` | still reproduces: second run answered `I do not have a record of a code word.` | `examples/recheck_findings.py` |

Environment: Windows 11, Python 3.14, OpenMinion 0.1.24, Gemini (`gemini-3.1-flash-lite`) via the
`gemini` provider preset.

## What worked
- `@tool(min_scope="READ_ONLY", idempotent=True)` tools run without a prompt, as documented.
- A bare `@tool()` that writes a file triggers `approval_callback` before it runs.
- On the demo repo the agent found all 4 planted doc/code mismatches (see EXPECTED_DRIFT.md).

## What did not / rough edges
1. **Callback errors are hidden.** `approval_callback` is called with `(tool_name, args, approval_id)`,
   but the README/getting-started do not show the signature. A 1-argument callback raised a
   `TypeError` inside the turn state machine, which the SDK turned into a normal-looking reply
   (`State machine error: ... takes 1 positional argument but 3 were given`) instead of raising.
   Expected: the exception reaches the caller, or the docs show the callback signature.
2. **`output_type` does not show the schema to the model.** `Agent(output_type=Model)` only parses the
   reply as JSON. A model told to "reply with answer=hello" answered in prose and validation failed.
   Workaround: put `Model.model_json_schema()` in `instructions`. Even then the model sometimes ends
   with prose after a tool call, so the CLI falls back to printing `AgentOutputValidationError.raw_text`.
3. **Replies are prefixed with the agent id** (`default: ...`), so raw replies are never valid JSON by
   themselves and rely on the SDK's JSON-extraction fallback.
4. **Large default prompt vs free tiers.** Even `Agent(instructions="...").run("Say hi")` returned
   HTTP 413 on Groq's free tier for 3 models (`gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`:
   request too large for tokens per minute), so the SDK's built-in prompt is large.
   On 0.1.25, `result.stats` puts a number on it: the turn that only converts a ~1 KB report to
   JSON (no tools) used `input_tokens: 8499`, `output_tokens: 235`, `llm_calls: 3`. On
   openminion-eval (37 docs, 160 .py files) one run stopped with "token budget constraints" before
   checking any claim. The app now treats `claims_checked == 0` as a failure, not a clean pass.
5. **Provider errors can look like model output.** With a 429 or timeout, runs sometimes hung until
   `timeout_seconds` instead of surfacing `RATE_LIMITED` quickly.
6. **Recommended model in `setup --list-providers` was stale for Groq**: `llama-3.3-70b-versatile`
   returned 404 on the account tested. The same thing happened on Gemini: `setup` accepted
   `gemini-2.5-flash`, which is listed by the Gemini models API, but every request returned 404.
   `setup` says "Connection not tested; no provider request was made", so a bad model name only
   shows up on the first real run. A `--test` flag on `setup` would catch it.
7. **A canned guardrail reply comes back as a completed run.** With `gemini-flash-lite-latest`, a
   multi-step request with a search tool plus a tool that needs approval returns, with no tool call and no error:
   `I could not safely update the task conditions. Please restate the current task and its required conditions.`
   Minimal repro (instructions are just "You are helpful."):
   | tools | message | result |
   |---|---|---|
   | 6 tools incl. `write_report` (`@tool()`) | "Check the docs of the repo at demo_repo for drift from the code." | canned reply |
   | same 6 tools | "List the markdown docs in the repo at demo_repo." | correct answer |
   | 5 read-only tools (no `write_report`) | drift message | full drift analysis |
   Expected: the run does the work, or fails with a typed error the caller can catch. Actual: a
   normal-looking reply, so callers cannot tell it apart from a real answer (same class as #804).
   Dropping either `search_code` or `write_report` makes it go away. Reported as
   [openminion#870](https://github.com/openminion/openminion/issues/870) with a standalone repro.
8. **HTTP 503 from the provider is reported as a generic `PROVIDER_ERROR`**, not a retryable code
   like `RATE_LIMITED`, so callers must string-match `"HTTP 503"` to retry (see `main.py`).
9. **Asking for a JSON output format in `instructions` makes the entry step skip tools.** With
   "reply ONLY with JSON" plus an example in the instructions, 4 of 5 runs of `gemini-3.1-flash-lite`
   answered at once with an empty JSON (`claims_checked: 0`). Telemetry shows `brain.entry` with
   `route: respond` and `tool_call_names: []`. Workaround: no format in the instructions; ask for
   JSON in a second turn after the tool work. Related to #853 (the schema has to go somewhere).
10. **`session_id` alone does not continue a conversation.** Two `agent.run` calls on the same
   `Agent` (same `session_id`) start two threads: telemetry shows a new `::conv:<uuid>` per run, and
   turn 2 answered "I do not have a record of a code word". Passing `thread_id=r1.thread_id` on turn
   2 fixes it (it then answered `PELICAN-4817`). Not a bug, but easy to miss: the getting-started
   docs talk about sessions, and nothing says follow-ups need `thread_id`. Also, when turn 1 raises
   `AgentOutputValidationError` there is no result object, so its `thread_id` is lost; we pass the
   saved report text in turn 2 instead. Repro:
   ```python
   r1 = agent.run("Remember this code word: PELICAN-4817. Reply only OK.")
   agent.run("What code word did I ask you to remember?")                         # forgets
   agent.run("What code word did I ask you to remember?", thread_id=r1.thread_id) # remembers
   ```

## What we learned (product feedback, most important first)

1. **A run should say whether it did the work.** Findings 1, 7 and 9 all end the same way: the run
   looks completed, but no tool ran or a guardrail replied. A `result.status` (for example
   `completed`, `clarify`, `guardrail_stopped`) plus the list of tool calls made would let an app
   tell a real answer from a canned one without reading the reply text. We had to check for a
   written report file instead.
2. **`output_type` should send the schema to the model**, or the docs should say it only parses
   (#853). Putting the format in `instructions` has a cost (finding 9), so the SDK is the right owner.
3. **Typed, retryable provider errors.** 429 is `RATE_LIMITED`, but 503 and timeouts are a generic
   `PROVIDER_ERROR` (finding 8). One `retryable` flag on `ProviderError` would remove string matching.
4. **Show callback signatures in the getting-started docs**, and let callback exceptions reach the
   caller (#852).
5. **Document that follow-ups need `thread_id`** (finding 10), and put `thread_id` on
   `AgentOutputValidationError` so a failed parse can still be continued.

What worked well: the `@tool(min_scope="READ_ONLY", idempotent=True)` / `@tool()` split made the
safety model easy, and telemetry (`brain.entry`, `brain.task_context.rejected`) was enough to find
root causes without reading SDK source.
