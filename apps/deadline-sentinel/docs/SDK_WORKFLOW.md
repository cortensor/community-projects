# OpenMinion SDK workflow (0.1.26)

1. `from openminion import Agent, tool` — documented import works
   (top-level `dir(openminion)` does not list them; lazy loading).
2. `@tool(min_scope="READ_ONLY", idempotent=True)` on `deadline_brief`
   so the default action policy (`mode=auto`,
   `default_action=require_confirm`) runs it without a prompt.
3. `Agent(instructions=..., tools=[deadline_brief],
   session_id="deadline-sentinel-demo")` as a context manager;
   `agent.run(prompt)` returns `result.text` / `result.session_id`.
4. Session persists in `.openminion/state/` (`openminion sessions list`).
5. Deterministic core (`classify`/`build_brief`) is pure Python:
   urgency windows (closed/critical ≤24h/urgent ≤72h/soon ≤14d/later),
   blockers (entry fee > $2, upfront KYC, X-post requirement),
   actionable-first sorting. Unit-tested offline (6 tests).
6. Provider swap for a real model: `openminion setup --provider
   openrouter` (or `cortensor-portal`, `groq`, `ollama`); same code.
