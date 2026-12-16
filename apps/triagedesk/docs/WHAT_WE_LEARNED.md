# What we learned

Actionable feedback from building TriageDesk on `openminion==0.1.27`
(Python 3.12, Linux), demo provider Groq free tier. Portal / Gemma4 were
not tested - no access; they are optional for qualification.

1. **Recommended model was already retired.** `openminion setup
   --list-providers` recommends `llama-3.3-70b-versatile` for Groq, but the
   first real run failed with a provider HTTP 404: the model does not exist
   or is not accessible. Same for `llama-3.1-8b-instant`. Suggestion:
   `setup --check-provider` should be the default path, and recommended
   model lists need a freshness check (or a live models-endpoint probe)
   before a hackathon, because a new builder's first run failing looks like
   an SDK bug. Credit where due: the failure surfaced as a clean typed
   `ProviderError` with code, message, and provider request ID - easy to
   diagnose, no stack-trace spelunking.
2. **Cold start is slow enough to plan around.** Importing the SDK and
   starting a turn took tens of seconds in our environment before any model
   latency; a 120s caller timeout was too tight for a forced-two-tool turn
   on a reasoning model. Suggestion: document realistic timeout guidance per
   workflow shape (forced tools + typed output), and consider a progress /
   heartbeat callback example in the quickstart so demo videos do not look
   hung. `run_stream` exists - the quickstart should show it earlier.
3. **Forced tools + deterministic scoring is a strong pattern.** Making the
   model call auditable Python tools for labels/severity, then only write
   the reply, gave output a maintainer can trust and unit-test offline.
   Suggestion: ship this as an official recipe ("model reads and writes,
   code decides") - it is exactly what triage/QA/monitoring agents need.
4. **Typed output failure is honest.** `AgentOutputValidationError` keeping
   `raw_text` is the right call; nothing silently invents a valid object.
   Suggestion: add a one-retry-with-schema-reminder helper, since small
   free-tier models occasionally wrap JSON in prose.
5. **Echo provider is clearly labelled - keep it that way.** Docs say echo
   "does not call a model and cannot prove model-selected tool use". That
   honesty helped us not fake a demo. Suggestion: make `doctor --check-turn`
   print provider + model + latency in one summary line for screenshots.
6. **Config is reproducible and secret-free.** Project-scoped
   `./.openminion/agents.json`, key from env, `doctor` security checks
   (permissions, secret redaction posture) all passed. That made the repo
   safe to publish as-is. Suggestion: a `openminion config export --redacted`
   for attaching config to bug reports.
7. **What we would test next with Portal access:** same `app.py`, provider
   switched to `cortensor-portal` (model `oss-20b`), compare tool-call
   reliability, latency, and typed-output success rate against Groq. The
   config-only switch is a genuine strength - please keep provider parity
   for forced tools and structured output documented per provider.
