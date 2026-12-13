# Building blocks tested

What this project exercises in OpenMinion 0.1.26, and what happened.

## Tool decoration and scopes

Two tools are declared `@tool(min_scope="READ_ONLY", idempotent=True)` and ran
without any confirmation prompt. The save tool is declared `@tool(dangerous=True)`
with no `min_scope`, which lands on the default `WRITE_SAFE` classification with
unknown reversibility, and it was confirmed before running. That matches the
documented behaviour.

**Rough edge.** `min_scope="WRITE"` is not a valid scope, but the decorator
accepts it. The failure appears at run time as
`State machine error: RUNTIME_ERROR: 'WRITE'` after the tool had already been
chosen. A bad scope should fail where the tool is declared, with the list of
valid scopes in the message.

## Approval callback

`agent.run(..., approval_callback=...)` receives `(tool_name, args, approval_id)`.
It fired once per write attempt, with the full argument dict, which is enough to
show a person exactly what is about to happen. Returning `False` produced
"Confirmation denied. The action was not run." and no file was written. Good
contract.

## Sessions

Both turns ran under `session_id="release-note-demo"` and shared history. The
session id came back on the result object, which made it easy to print.

## Provider switching

The same agent code ran against Ollama (local) and OpenRouter (hosted) with only
`openminion setup` changing. No code change, which is the point of the provider
boundary.

## Error handling

`ProviderError` surfaced the upstream HTTP status and the provider's own message,
including the raw 429 body from OpenRouter when a free model was rate-limited.
That is enough to decide whether to retry or switch models.

`TurnTimeoutError` fires at a 90 second default. On a slow machine that default
is easy to hit and the message names the limit, but the timeout can only be set
per `agent.run(..., timeout_seconds=...)`, not on the `Agent` constructor.

## Diagnostics

The runtime's `openminion doctor --check-turn` gave a clear pass on the
configuration and one warning worth reading: external content surfaces enabled
without explicit boundary wrappers. For an agent that reads commit messages,
that warning is relevant, because commit subjects are untrusted text.
