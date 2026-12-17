# What We Learned — BriefAgent

Actionable feedback from building on OpenMinion 0.1 for Cortensor Hackathon #5.

1. **Freshness guard needs an escape hatch.** When the freshness verifier
   cannot be satisfied, the closure guard loops until the time budget dies
   (zero tool calls in 10+ min, twice, on a reasoning model). A bounded
   retry count with a structured "could not verify" final answer would turn
   a hang into a useful result.
2. **Document runtime provider ids vs preset ids.** Preset ids
   (`cortensor-portal`, `cortensor-router`) look like provider ids but are
   not; the working pattern is runtime provider + overrides. One table in
   the docs would save every builder this debugging round.
3. **Sanitize `NO_PROXY` for httpx.** Bracketed IPv6 entries crash URL
   parsing (`Invalid port: ':1]'`). The SDK could strip or quote them
   internally instead of every app doing it in its launcher.
4. **Session id charset should be validated early.** A `#` in the session id
   silently broke memory scope. Reject or slugify at construction with a
   clear error.
5. **Token-budget defaults should fit tool workflows.** 100k total budget
   starves search+fetch+synthesize runs; either raise the default or surface
   budget exhaustion as a first-class result instead of a stall. Reused
   sessions reloading an exhausted budget is a footgun worth a warning.
6. **Deterministic tool guardrails belong in the SDK.** "Search at most
   once, fetch at most N" is a common pattern; a declarative per-tool call
   budget would beat instruction-only enforcement, which models ignore.
7. **Cortensor access path needs a self-serve on-ramp.** The hosted gateway
   is healthy (`/health` 200) but Portal signup was unreachable from our
   environment and router trial routes hung with zero tasks processed.
   A documented trial key or a status page for trial capacity would let
   hackathon builders actually exercise native inference.
8. **What delighted us:** native tool calls + approval-gated writes made the
   safety story trivial — the only write in the app sits behind a callback,
   and provider switching really is one flag. The honest "could not verify"
   behaviour, once instructions forbade background knowledge, was exactly
   right for a research agent.
