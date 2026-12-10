# What We Learned — BuidlProof

Built with the OpenMinion 0.1 Python SDK (`openminion==0.1.22`) for Cortensor
Hackathon #5. Full detail, with reproduction notes, is in
`BUILDING_BLOCKS_TESTED.md` in this directory and in the standalone repository:
https://github.com/Ajengayukusu/buidlproof

1. **The SDK's public surface is small and honest.** Agent, tool, subagent,
   Handoff, MemoryBundle, and typed results cover a real application without
   reaching into internal modules.

2. **Deterministic tools plus an LLM orchestrator beats either alone for
   verification work.** The verdicts stay reproducible; the agent adds
   delegation and explanation. Every claim in our demo that matters can be
   re-checked without a model.

3. **Document the untested surface.** "Implemented against the real signature,
   not yet run live" is a stronger submission statement than a screenshot of a
   run that never happened. Our Portal integration is labelled exactly that
   way.

4. **Pass the model to `subagent()` explicitly.** A child built without a
   model carries `model=None`; what it then runs on depends on workspace
   config defaults, not on the parent agent. On 0.1.22 our children silently
   landed on the echo provider and parroted prompts instead of calling their
   tools. The parent's model is not inherited.

5. **A `provider:model` string is sent to the provider verbatim.** Setting the
   Agent model to `openrouter:<model-id>` fails at the provider with HTTP 400.
   The model must be the plain model ID, with the provider taken from config.
   A config-time validation error would be kinder than a provider-side 400.

6. **Bracketed IPv6 entries in `NO_PROXY` kill every provider call.** With
   `NO_PROXY` containing entries such as `[::1]` (the default in many
   container and VPN environments), the provider request dies with
   `Invalid port: ':1]'` before any HTTP happens. Root cause is httpx 0.29's
   proxy parsing (encode/httpx#3221); OpenMinion builds its provider clients
   with default environment handling, so the SDK inherits the crash. Verified
   on 0.1.22 and re-verified on 0.1.25. Workaround: strip the brackets or the
   proxy variables. A separate issue with a minimal reproduction has been
   filed upstream.

7. **Free-tier model quotas shape agent design.** OpenRouter's free tier
   allows 50 model requests per day. A five-category audit with retries can
   exhaust that in one morning; batching claims per turn and keeping a
   deterministic fallback path is not optional on free tiers.

8. **Portal onboarding blocked us completely, and that is product feedback.**
   Following the hackathon team's own directions, we tried to sign up for the
   Portal to obtain an API key. Both OAuth providers (Google and Discord)
   authorised cleanly, but the human-verification step on the Portal sign-in
   flow reset or failed to load on every attempt (20+ attempts over five
   days, two browsers, plus a phone attempt), so no account and no key could
   ever be created. The Portal is optional for this hackathon and we were not
   penalised, but a sign-up gate that rejects legitimate browsers this
   consistently will quietly lock out other builders too.
