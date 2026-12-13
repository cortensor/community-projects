# What We Learned

Notes for the OpenMinion team, and for anyone building a small agent
on the 0.1 SDK.

## The good parts

- The Python API does what the README promises. `Agent` with
  `instructions`, `tools`, `session_id`, and an explicit `model` is
  genuinely a ten-line setup, and the `@tool` decorator with
  `min_scope="READ_ONLY"` behaves exactly as documented: read-only
  tools run without a confirmation prompt.
- The OpenRouter preset works out of the box once the credential is in
  `OPENROUTER_API_KEY`. No custom provider code was needed.
- Sessions are durable and simple. Passing the same `session_id` to a
  new process picked the conversation up, and the model used the
  earlier turns for context.
- The runtime's grounding checks are real. It refused to answer a
  finance question until the tool evidence carried a date, which is the
  right instinct for a market agent. It just needs to be discoverable.

## What would make the next build faster

1. **Warn when the default model costs money.** `config init
   --provider openrouter` writes `openai/gpt-4.1-mini` as the model
   with no hint that it is paid. A one-line note, or defaulting to a
   free model, would prevent surprise bills.
2. **Document the freshness verifier's date keys.** The exact set
   (`current_datetime`, `date`, `evidence_date`, `observed_at`,
   `published_at`, `query_time`, `retrieved_at`, `utc`) and the
   requirement that tool results be dicts, not JSON strings, belong in
   the tool authoring guide. We found them by reading
   `modules/brain/runtime/verification/policy.py` after two failed
   runs.
3. **Sanitize `no_proxy` before building the HTTP client.** Bracketed
   IPv6 entries such as `[::1]` crash httpx with an `InvalidURL`
   that surfaces as a generic provider failure. Skipping unparsable
   entries would turn a confusing crash into a non-issue.
4. **Surface the underlying error.** The `ProviderError` message
   kept the `InvalidURL` text, which was enough to find the cause,
   but the wrapped traceback only appears with a debug run. A
   `--verbose` flag on one-shot runs that prints the provider error
   chain would shorten debugging a lot.
5. **A knob for the per-turn memory extractor.** It runs before the
   first tool call on every turn, even read-only ones. For short
   demo agents the extra seconds are noticeable; an opt-out for
   read-only turns would help.

## What we would do differently next time

- Start from the freshness verifier's expectations: return dicts with
  a `retrieved_at` timestamp from every tool, from the first draft.
- Keep the model id in exactly one place (the config) and read it
  from there, instead of repeating it in code.
- Budget one debug round for the HTTP layer. The proxy and `no_proxy`
  behavior of the sandbox was the first thing that broke, before any
  agent logic ran.
