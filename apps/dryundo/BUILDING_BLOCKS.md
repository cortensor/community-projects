# OpenMinion 0.1.27 Building Blocks Matrix

Tested against `openminion==0.1.27` on Python 3.13, using both the local `echo` provider and live providers (OpenRouter `openai/gpt-4o-mini`, `liquid/lfm-3-1.7b:free`; Groq `llama-3.3-70b-versatile`, `openai/gpt-oss-20b`).

## 10-Block Status Matrix

| # | Building Block | Status | Observed Behavior (openminion 0.1.27) | Repro |
|---|---|---|---|---|
| 1 | `Agent` lifecycle & config init | **rough edge** | `config init --provider echo` writes profile id `openminion`, not `echo`; `Agent(agent_id="echo")` raises `Unknown agent profile 'echo'`. | `findings/01_echo_profile_name.py` |
| 2 | `@tool` scopes (`READ_ONLY` / `dangerous=True`) | **worked** | `min_scope="READ_ONLY"` and `dangerous=True` attach cleanly to `tool_decl`; live OpenRouter turns invoke real Python `@tool` functions. | `tests/test_sdk.py` |
| 3 | `forced_tools` | **rough edge** | On `echo`, `forced_tools=["ping_tool"]` never calls the tool and returns `tool_calls_count: "0"` (string). On live OpenRouter (`openai/gpt-4o-mini`), the Python tool **did** run and `tool_calls_count` returned `"1"` (still a string, not an int). | `findings/02_echo_vs_live_forced_tools.py` |
| 4 | `output_type` (Pydantic structured output) | **rough edge** | Against `echo`, raises `AgentOutputValidationError` (`raw_text` is plain echo prose). Works on live models that return JSON. | `findings/03_echo_vs_live_output_type.py` |
| 5 | `approval_callback` | **worked** | Synchronous `(tool_name, args, approval_id) -> bool` bridge works; Deny blocks write execution and leaves target SQLite file SHA-256 unchanged. | `tests/test_approvals.py` |
| 6 | `session_id` pinning | **worked** | Session IDs are strictly bound to one agent profile; reusing a session across profiles raises an explicit error, so DryUndo prefixes IDs with provider. | `findings/04_session_bound_to_agent.py` |
| 7 | `subagent(..., memory_posture=...)` | **broken** | `subagent(parent, memory_posture="read")` raises `ValueError: developer subagent memory grants are not bound in v1`. | `findings/05_subagent_memory_posture.py` |
| 8 | `Handoff(name=...)` | **rough edge** | `Handoff(target=Agent(name="reviewer"))` registers `transfer_to_reviewer`, whereas passing `name="reviewer"` omits the `transfer_to_` prefix. | `findings/06_handoff_name_prefix.py` |
| 9 | `result.metadata["model"]` | **broken** | Even on live OpenRouter turns (`openai/gpt-4o-mini` and `liquid/lfm-3-1.7b:free`), `result.metadata["model"]` reports `"brain-orchestrator"` instead of the actual model name. | `findings/07_metadata_model_brain_orchestrator.py` |
| 10 | `openminion doctor` & provider presets | **rough edge** | `doctor --json` passes (22 ok / 3 warn / 0 fail) on echo. `config init --provider groq` defaults to `llama-3.3-70b-versatile`, which returns HTTP 404 on Groq; `setup --list-providers` lists `cortensor-portal` while runtime `SUPPORTED_PROVIDERS` only accepts `cortensor`. | `runs/doctor/doctor.json` |
