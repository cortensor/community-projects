# OpenMinion 0.1 SDK Workflow

`openminion-release-radar` uses the **`openminion==0.1.26`** Python SDK directly rather than wrapping subprocess CLI calls.

## 1. Declaring Safe Repository Tools (`src/tools.py`)

Each scanner is registered with `@tool(idempotent=True, tags=(...))`:
- `scan_repository_layout(root_dir: str) -> dict`: Walks the directory (skipping `.git`, `node_modules`, `.venv`, build outputs) and reports file counts, README/LICENSE presence, test files, and `.github/workflows/`.
- `scan_code_risks(root_dir: str) -> dict`: Checks text files against secret patterns (OpenAI, GitHub PAT, AWS keys, PEM headers), `TODO`/`FIXME` markers, and oversized files (`>800` lines).
- `inspect_manifests(root_dir: str) -> dict`: Reads `package.json`, `pyproject.toml`, and `requirements.txt` for scripts, license, and dependency counts.

## 2. Bootstrapping `APIRuntime` & `Agent` (`src/triage_agent.py`)

1. `APIRuntime.from_config_path(str(config_path), logging_mode="interactive")` loads `.openminion/agents.json`, initializes SQLite storage (`SessionStore`, `IdempotencyStore`, `retrieve`), loads built-in plugins/tools, and prepares the configured LLM runtime (`ollama` or `cortensor`).
2. `runtime.capability_runtime_diagnostics()` is queried prior to execution to record active provider, brain, and tool subsystems.
3. `Agent(...)` attaches our three `@tool` functions inside a `temporary_registration_scope()`.

## 3. Policy-Gated Execution & Session Persistence

- During `agent.run(prompt, timeout_seconds=180.0, approval_callback=approve_readonly_tools)`, OpenMinion's action policy intercepts tool invocations and invokes `approve_readonly_tools(tool_name, tool_args, reason)`.
- Only `SAFE_READONLY_TOOLS` are approved; every decision is recorded in `policy_approvals` in the output JSON.
- Passing `--session <id>` persists turns in `.openminion/state/openminion.db`, inspectable afterward via `openminion --home-root . sessions list`.
- When `--strict-output-type` is disabled (default for small local models), `parse_or_fallback_report()` extracts and validates any emitted JSON against the `ReleaseTriageReport` Pydantic model after stripping the console `"openminion: "` prefix.
