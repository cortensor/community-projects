# What We Learned

Actionable feedback from building BukuWarung on OpenMinion 0.1.27, from the
perspective of a small builder on free-tier models.

1. **The typed `Agent` API is the right front door — document it first.**
   `Agent(instructions=..., config_path=..., tools=[])` + `agent.run()`
   worked on the first try and fits free-tier token limits. We only found
   it by reading the installed package; the CLI (`openminion run`) is what
   a newcomer tries first, and its default turn payload 413s on Groq's
   free tier before any model decision happens.

2. **Ship a "free tier" profile.** A config preset with a minimal toolset,
   trimmed system prompt, and a currently-available default model per
   provider would remove the three biggest first-run failures we hit:
   stale default model (`llama-3.3-70b-versatile` not callable on our key),
   413 on default CLI turns, and hand-editing `agents.json` to fix both.

3. **Approval-needed should be a structured result, not reply text.**
   When the action policy requires confirmation inside a non-interactive
   `Agent.run()`, the confirmation prompt becomes `run.text`. An exception
   or `run.state == "awaiting_approval"` with the pending tool call would
   let apps actually implement approval UX.

4. **Closure-judge failures need a fallback answer.** Our tool-using turn
   executed the tool correctly, then returned no answer at all
   ("closure judgment unavailable; turn marked unverified"). Returning the
   last model text flagged as unverified would be far more useful than an
   empty turn after 11k input tokens.

5. **`output_type` needs the runtime to meet the model halfway.** Replies
   arrive wrapped (`respond(answer="...")`) or as prose, so strict JSON
   coercion fails. Either unwrap known envelopes before validating, or
   extract the first JSON object (we had to write that extractor ourselves;
   it is ~20 lines and every structured-output user will need it).

6. **Error messages should name the likely cause.** `InvalidURL: Invalid
   port: ':1]'` was httpx choking on `all_proxy`/`NO_PROXY` env vars in a
   sandboxed environment. Catching proxy-parse errors and saying so would
   turn an hour of debugging into a minute.

7. **`doctor` and `config export` are genuinely good.** The security
   posture report and secret-stripping export are the kind of thing small
   builders actually use. Just move bootstrap INFO logging off stdout (or
   behind `--verbose`) so the report is pipeable.

8. **Memory needs a discoverable default.** `memory blocks list` demanding
   `--sqlite <path>` with no pointer to the session DB makes the feature
   undiscoverable. Defaulting to the configured storage path would fix it.

What worked well and should not change: `api_key_env` secret indirection,
the `@tool` scope-classification docstring, `run.stats` transparency,
session persistence with zero setup, and the echo provider for offline
wiring tests.
