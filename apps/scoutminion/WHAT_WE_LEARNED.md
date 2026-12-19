# What We Learned

1. **httpx + bracketed IPv6 in `NO_PROXY` = opaque failure.** Every provider
   call failed with `ProviderError: ... Invalid port: ':1]'`. Root cause is
   httpx 0.29 parsing `NO_PROXY` entries like `[::1]`; the wrapped provider
   error hides that completely. *Suggestion:* surface the underlying URL-parse
   error (and the env var involved) in provider diagnostics.
2. **Headless `Agent.run()` silently stalls on the action policy.** With a
   setup-generated config, a first tool call ends the run with a console
   confirmation prompt — or, in an SDK script, a deflection ("I could not
   safely update the task conditions…"). The starter quickstart never mentions
   `approval_callback`. *Suggestion:* raise a typed `ApprovalRequired` error
   in non-interactive contexts instead of ending the turn.
3. **Reusing one parent agent across subagent runs causes deflections.**
   Later `subagent().run()` calls intermittently return the task-conditions
   refusal (raw text is prose, so it surfaces as a validation error). A fresh
   coordinator per source eliminated most of it (run success 1/4 → 4/4).
   *Suggestion:* document the intended parent/session lifecycle for batch
   delegation, or isolate subagent task state by default.
4. **A hosted gateway anonymised entities in the request.** Dates, locations
   and URLs reached the model as `<DATE_TIME>`, `<LOCATION>`, `<URL>` — proven
   gateway-side by calling two different models directly (byte-identical
   placeholders, no SDK involved). Extraction of deadlines silently degraded
   to nulls. *Lesson for builders:* smoke-test any custom endpoint for entity
   fidelity before trusting structured extraction; ScoutMinion's deterministic
   fact anchors exist because of this.
5. **A second gateway was accurate but impractically slow through the SDK**
   (>4 min for one small extraction vs ~30 s on the first gateway), with
   intermittent 503s on one model. Provider choice dominates agent latency;
   per-call timing in diagnostics would help builders see this.
6. **Structured output with an open-weight model failed strict validation on
   most replies** — Markdown fences, an agent-name prefix (`scout: …`),
   boolean `solo_allowed`, prose `format`, `null` for required strings,
   near-miss keys (`title` for `name`). `AgentOutputValidationError.raw_text`
   made a bounded repair layer possible (it rescued the majority of runs).
   *Suggestion:* strip fences/prefixes and coerce obvious type drift in the
   runtime's validator before failing, or add a documented repair hook.
