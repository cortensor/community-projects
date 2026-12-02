# Building Blocks Tested (`openminion==0.1.24`)

This document details every OpenMinion 0.1 Python SDK building block exercised by **MinionCheck** against `gemini-3.5-flash-lite` (and `gemini-3.6-flash` during setup diagnostics).

| Building Block | API Surface Tested | Outcome | Observed Behavior & Rough Edges |
| :--- | :--- | :--- | :--- |
| **Agent Lifecycle** | `with Agent(name=..., agent_id=..., instructions=..., tools=..., forced_tools=..., output_type=..., session_id=...) as agent:` | Worked | Clean context-managed setup/teardown. Requires `.openminion/agents.json` in the active working directory (`ConfigManagerError` if run from a different CWD without `OPENMINION_HOME`). |
| **Decorated Tools** | `@tool(min_scope="READ_ONLY", idempotent=True)` | Worked | Automatic JSON schema generation from Python type hints and docstrings; easy to unit test directly in `pytest`. |
| **Forced First Tool** | `forced_tools=["scan_repository_structure"]` | Worked | Reliably triggered `scan_repository_structure` first, followed by the model choosing `check_secret_hygiene`, `check_submission_checklist`, and `run_pytest_suite`. |
| **Streaming Progress** | `agent.run_stream(prompt, on_delta=...)` | Worked | Emitted `[tool_started]` and `[tool_completed]` lifecycle events in real time for all 4 tools. |
| **Structured Output** | `output_type=TriageReport` (Pydantic `BaseModel`) | Worked with workaround | Without explicit JSON keys in `instructions`, `gemini-3.5-flash-lite` returned Markdown prose or renamed keys (`recommendations` instead of `recommended_actions`), raising `AgentOutputValidationError`. Adding the schema + defaults in `TriageReport` resolved this. |
| **Durable Sessions** | `session_id="demo-run-1"` across `audit` and `ask` | Worked | `minioncheck ask` resumed the SQLite-backed session and summarized the repository state cleanly. |
| **Subagent Delegation** | `subagent(agent, name="security_reviewer", tools=[check_secret_hygiene])` | Mixed | Works as designed, though reusing a session across repeated runs in a workspace with `.openminion/` occasionally triggered `I could not safely update the task conditions`. |
| **Provider Setup & Doctor** | `openminion setup --provider gemini`, `openminion doctor --check-turn` | Mixed | `setup --list-providers` recommends `gemini-3.6-flash`, which hit `httpx.ReadTimeout` / `TurnTimeoutError` (90s) on the OpenAI-compatible endpoint. Switching to `gemini-3.5-flash-lite` succeeded immediately. |
