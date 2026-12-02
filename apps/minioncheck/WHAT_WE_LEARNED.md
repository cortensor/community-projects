# What We Learned

Actionable product feedback from building and running **MinionCheck** on `openminion==0.1.24`:

1. **Inject `output_type` JSON Schema Automatically:**
   When a developer passes `output_type=MyPydanticModel` to `Agent(...)`, OpenMinion should automatically append `MyPydanticModel.model_json_schema()` (or pass `response_format` where supported) instead of relying solely on the user's `instructions` string. In our testing with `gemini-3.5-flash-lite`, omitting the explicit schema in `instructions` caused Markdown prose or key-renaming (`recommendations` vs `recommended_actions`) and triggered `AgentOutputValidationError`.

2. **Refresh Recommended Provider Models (`openminion setup --list-providers`):**
   The `gemini` preset currently recommends `gemini-3.6-flash`, which timed out (`ReadTimeout` / `TurnTimeoutError` after 90s) on Google's OpenAI-compatible endpoint, whereas `gemini-3.5-flash-lite` responded in ~1–2 seconds and completed all 4 tool calls cleanly. Keeping preset recommendations verified against live endpoints prevents first-run timeouts for new builders.

3. **Workspace-Independent Config Resolution (`ConfigManager.load`):**
   Running `openminion setup` in one directory saves `.openminion/agents.json` relative to that CWD. Running the SDK from a subdirectory or another CWD then fails with `ConfigManagerError: config file not found` unless `OPENMINION_HOME` is set. Falling back to a user-level config (`~/.openminion/agents.json`) when no local `.openminion/` exists would make CLI/SDK scripts portable across directories.

4. **Standardize `on_delta` Event Keys:**
   `on_delta` event dictionaries currently use `kind` or `type` depending on the event source. Normalizing a consistent `kind` + `tool_name` contract makes building streaming terminal/UI wrappers simpler.
