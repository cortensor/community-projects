# What we learned

Actionable feedback from building a real agent on the OpenMinion 0.1 Python SDK.
Each item has the reproduction that produced it.

## 1. Add a generic OpenAI-compatible provider, or a `provider add` command

Today a developer with a Gemini, vLLM, LiteLLM, Azure or GitHub Models endpoint
must edit `providers.openai.base_url` in JSON. That override silently changes the
meaning of the profile: `openai.api_key_env` still says `OPENAI_API_KEY`, so the
next developer inherits a config that lies about where it points.

**Suggestion:** a `providers.custom` profile with `base_url`, `api_key_env`,
`model` and `api_style` fields, or `openminion provider add --id gemini
--base-url ... --api-key-env GEMINI_API_KEY`, which writes a named profile that
`--provider` can select.

## 2. Give applications a request-size budget

Measured on 0.1.27: a 1,398-character prompt produced a 22,422-character action
request, of which 12,017 was a task-context system message and 7,668 was tool
schemas. Every free-tier provider with a 16k-character cap rejects the request,
and the error arrives as an opaque `HTTP 413` from the provider with no hint that
the application can do anything about it.

**Suggestion:** `context.max_request_chars` with a documented trim order
(tool catalog text, task context, then history), and a `lean` profile flag that
skips the clarifier/task-context scaffolding for single-shot programmatic turns.
Even a `dry_run` mode that reports the assembled request size would let an
application choose a provider instead of discovering the limit at runtime.

## 3. Make tool errors data, not exceptions

A tool that raises ends the turn. For an agent whose value is triage, "this fact
is unknown because the source rate-limited me" is a normal outcome that the model
should reason about. Returning a structured tool error (`{"error": "...",
"retryable": true}`) into the transcript, with a policy flag such as
`tools.on_error="return"`, would remove a whole class of run failures.

## 4. Declare parameter schemas for the built-in memory tools

`memory.write`, `memory.search` and `memory.forget` are registered with
`parameters={}` (`src/openminion/tools/memory/registrar.py`). The model must
invent the argument names, and small models do. Declaring them (scope, type, key,
text, record_id) would make memory usable without a description-reading model.

## 5. Report which side failed on structured output

When `output_type` is set and the provider answers the schema round with prose,
the raised `AgentOutputValidationError` carries that prose as `raw_text`, so the
message reads like a schema mismatch in the application. Distinguishing "provider
does not support this round" (capability) from "model returned a malformed
object" (content) would save an hour of debugging.

## 6. Publish the assembled request size in `stats`

`AgentRunResult.stats` already reports calls and tokens. Adding
`request_chars_last`, `max_request_chars` and `trimmed_blocks` would let an
application log its own cost profile and pick providers it fits.

## 7. A keyless endpoint still needs a non-empty key

A local or keyless OpenAI-compatible endpoint fails with

```
OpenAI provider selected but API key is missing. Set providers.openai.api_key or export OPENAI_API_KEY.
```

when both `api_key` and `api_key_env` are empty, so every test or demo against a
loopback gateway needs a dummy value. A `requires_credential: false` flag on a
profile (the provider list already carries that field for Ollama) would let a
keyless profile validate.

## 8. Two turns answer in prose before they answer in JSON

On two different models, a single prompt that both asks for a written ranking and
offers a write tool produced prose ("radar: acme/widget#12: Fix parser…") after the
tool call, while the same prompt without tools produced valid JSON. Splitting the two
jobs — rank with no tools, then a separate forced `write_shortlist` call — made both
reliable. This is a prompt-design note as much as an SDK note, but the SDK could help
by offering a "structured answer required, tools allowed" mode that keeps the final
turn in the schema.

## What we kept because it worked

- `@tool` with type hints is the right amount of API: a function, a docstring and
  a scope, nothing else.
- Scope-based policy classification (`READ_ONLY` runs, a write asks) matched the
  documented behaviour on the first try and needed no configuration.
- `session_id` + `resume=True` for cross-process continuity is exactly the shape
  an application wants; no custom thread bookkeeping was necessary.
- `stats` on the result (calls and tokens) made a cost line in the report trivial.
