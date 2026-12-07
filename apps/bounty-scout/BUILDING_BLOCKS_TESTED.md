# Building Blocks Tested

SDK: OpenMinion 0.1 Python SDK (`openminion==0.1.1`), Cortensor Hackathon #5.

- **Agent execution** - `Agent` context manager + `run()`; works as documented.
- **Models** - `model="provider:model"` override works; custom
  OpenAI-compatible endpoints work via `openminion setup`.
- **Tools** - `@tool` with `idempotent` / `min_scope` works; the model called
  `fetch_page` correctly on the first try.
- **Permissions** - read-only tool scopes behave; write actions kept out of the
  model loop by design.
- **Sessions** - `session_id` persists across runs in the local state DB.
- **Memory** - profile instructions persist; session recalls past evaluations.
- **Delegation** - `subagent(parent, ...)` with `output_type` + `timeout_seconds`
  works; the child returned validated `BountyFacts`.
- **Diagnostics** - `openminion doctor --check-turn` verified the provider.
- **Typed outputs** - Pydantic `output_type` enforced; invalid replies raise
  `AgentOutputValidationError` (caught and retried).
