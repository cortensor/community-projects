# What We Learned — Actionable OpenMinion `0.1.25` Product Feedback

> Field notes from building, testing, and benchmarking **Cortensor Release Guard** (`openminion==0.1.25`, Python `3.12.1`, Windows 11, local Ollama `qwen3:8b`, and `echo` provider).

## What Worked Surprisingly Well

1. **Tool risk differentiation (`@tool(min_scope="READ_ONLY", idempotent=True)` vs default `WRITE_SAFE`):**
   - Separating read-only inspection (`list_repo_files`, `read_repo_file`, `inspect_python_symbols`, `inspect_cli_flags`) from state-changing actions (`emit_release_seal`) worked cleanly on the first run.
   - OpenMinion's `ActionPolicy` paused right before `emit_release_seal`, invoked `approval_callback(tool_name, args, approval_id)`, and recorded the approval event without blocking read-only exploration.
2. **Embedded `APIRuntime` lifecycle + session reuse:**
   - Configuring `runtime.daemon_auto_start=False` and `runtime.process_mode="embedded"` via `OpenMinionConfig().to_dict(persistence=True)` made `APIRuntime.from_config_path(...)` reliable inside CI, `pytest`, and standalone CLI tools.
   - Reusing `agent.session_id` across a tool-calling turn and a formatter repair turn kept full tool-observation context intact in SQLite.
3. **Native Ollama tool calling (`tool_call_strategy: "native"`):**
   - Once switched from the default `"fallback"` preset to `"native"`, local `qwen3:8b` reliably chained 4 OpenMinion tools in sequence (`list_repo_files` → `inspect_python_symbols` → `inspect_cli_flags` → `emit_release_seal`) with zero crashes and `$0` API cost.

## What Broke or Created Real Builder Friction

1. **Structured output (`output_type=BaseModel`) + custom `@tool`s breaks local models:**
   - `Agent._build_payload()` (`openminion/api/agent.py:158-194`) never passes `self.output_type.model_json_schema()` to the runtime, and `OllamaProvider._resolve_ollama_schema_format()` (`openminion/modules/llm/providers/ollama/adapter.py:199-203`) only attaches Ollama's `format` JSON schema constraint when `is_schema_only_submit_output_tools(request.tools)` is `True`.
   - As soon as a builder attaches custom `@tool`s, local models receive no wire-level schema constraint and frequently return prose or `"openminion: ..."`-prefixed text (also tracked in `openminion/openminion#1022`), triggering `AgentOutputValidationError`.
   - **Our workaround:** Catch `AgentOutputValidationError` and run a same-session `tools=[]` formatter turn (`session_id=agent.session_id`), which works reliably but shouldn't require boilerplate in every app.
2. **Packaged wheel diagnostics (`openminion verify` and `openminion doctor`) fail out of the box on Windows:**
   - `openminion verify` (`openminion/cli/commands/verify.py:64-72`) resolves `Path(__file__).resolve().parents[4] / "tests"`, which points to `...\.venv\Lib\tests` in pip/wheel installs and fails unconditionally (`tests directory not found`).
   - Fresh `openminion config init` workspaces immediately fail `openminion doctor` (`supervision.cron_scheduler.primary: failed (stale_heartbeat_failed)` at `openminion/services/supervision/service.py:58`) even though the user never started a background daemon.
3. **CLI flag inconsistencies (`--demo` and `setup --json`):**
   - `openminion --demo run ...` fails with `config file not found: ...\.openminion\agents.json` before ever entering the demo path (related to `openminion/openminion#968`).
   - `openminion setup --provider ollama --no-chat --json` fails with `Setup failed: --json requires --list-providers.` (`openminion/cli/commands/setup.py:585`), even though `--help` lists `--json` without that restriction.

## Top 4 Concrete Improvements Recommended for OpenMinion `0.2`

1. **Propagate `output_type` JSON schema into `Agent._build_payload()` and support final-answer schema enforcement alongside `@tool`s:** Even if tools are registered, injecting a concise schema contract (or running a built-in schema-constrained finalization step on `AgentOutputValidationError`) eliminates the #1 pain point for local Ollama builders.
2. **Make `openminion verify` wheel-aware and `openminion doctor` daemon-state-aware:** Skip `verify unit` with `SKIPPED (packaged wheel install)` when no source `tests/` directory exists, and classify an unstarted `cron_scheduler` as `IDLE` / `INFO` rather than `FAIL (stale_heartbeat_failed)`.
3. **Make `--demo` truly zero-config and make `setup --json` work for non-interactive setup commands:** A builder trying OpenMinion for the first time should succeed with a single `openminion --demo run "..."` command with zero pre-created `agents.json`.
4. **Upgrade Ollama default `tool_call_strategy` or auto-select `"native"` for tool-capable models (`qwen3`, `llama3.1`, `mistral`, `gemma4`)**: Defaulting modern Ollama models to `"fallback"` hurts multi-tool reliability compared to `"native"`.

See [`OPENMINION_ALPHA_FINDINGS.md`](./OPENMINION_ALPHA_FINDINGS.md) for full reproduction commands, exact SDK file/line citations, and filed upstream issues ([`openminion/openminion#1023`](https://github.com/openminion/openminion/issues/1023), [`openminion/openminion#1024`](https://github.com/openminion/openminion/issues/1024)).
