# OpenMinion `0.1.25` Alpha Findings & Field Report (Windows + Python 3.12)

> Empirically observed while building **Cortensor Release Guard** (`openminion==0.1.25`, `Python 3.12.1`, Windows 11, local Ollama `qwen3:8b`, and `echo` provider). Every command, SDK file path, line number, and error message below was directly reproduced and deduplicated against the `openminion/openminion` issue tracker on 2026-12-07.

---

## 1. Building Blocks Tested

| Building Block | SDK / CLI Surface Tested | Outcome | Notes |
|---|---|---|---|
| **Package & Config Init** | `pip install openminion`, `openminion config init`, `OpenMinionConfig.to_dict(persistence=True)` | **Working** | Requires Python `>= 3.11`; installed `openminion==0.1.25` cleanly inside a dedicated `.venv`. Built-in provider presets include `ollama`, `cortensor-portal`, and `cortensor-router`. |
| **APIRuntime Lifecycle** | `APIRuntime.from_config_path(...)`, `runtime.close()`, `process_mode="embedded"` | **Working** | Initializes SQLite session store, `memory_v2` migrations (`v1_baseline`–`v10_capture_bundle_receipts`), and telemetry cleanly when `daemon_auto_start=False` and `process_mode="embedded"`. |
| **Declarative Agent & Sessions** | `openminion.Agent[str, AuditReport]`, `session_id` reuse across discovery + repair turns | **Working** | Reusing `agent.session_id` preserved full tool-call conversation context when recovering a prose reply into strict `AuditReport` JSON on local `qwen3:8b`. |
| **Authoring `@tool` + ActionPolicy** | `@openminion.tool(min_scope="READ_ONLY", idempotent=True)` vs default `WRITE_SAFE` (`idempotent=False`) | **Working** | Differentiated permissions worked end-to-end: read-only AST/file tools ran without confirmation, while `emit_release_seal` triggered `approval_callback(tool_name, args, approval_id)` and paused until approved. |
| **Local Model Tool Calling (Ollama)** | `providers.ollama.tool_call_strategy="native"` with `qwen3:8b` (`http://127.0.0.1:11434`) | **Working** | Native Ollama tool calling executed 4 real tools in sequence (`list_repo_files`, `inspect_python_symbols`, `inspect_cli_flags`, `emit_release_seal`) with `0` crashes (`APPROVED`). |
| **Typed Output Coercion** | `Agent(..., output_type=AuditReport)` (`pydantic.BaseModel`) | **Partial** | Validates JSON & extracts `{...}` post-hoc, **but does not propagate the JSON schema to the runtime or Ollama when custom `@tool`s are registered** (see Finding #1). |
| **Diagnostics CLI** | `openminion doctor`, `openminion verify`, `openminion setup --list-providers --json`, `openminion --demo` | **Rough edges** | `setup --list-providers --json` works cleanly, but `verify`, `doctor`, `setup --json`, and `--demo` hit alpha bugs in pip-installed Windows environments (see Findings #2–#4). |

---

## 2. Reproducible Alpha Bugs & Exact SDK Root Causes

### Finding 1 — `Agent(output_type=BaseModel)` does not propagate JSON schema to `APIRuntime` / `OllamaProvider` when custom `@tool`s are attached
- **Severity:** High (affects every local/small model combining `@tool` + `output_type`)
- **Upstream issue:** [`openminion/openminion#1024`](https://github.com/openminion/openminion/issues/1024)
- **Tracker check (2026-12-07):** Related to `openminion/openminion#1022` (`"openminion: "` prefix in `result.text`), `#720`, and `#726`, but the root gap between `Agent._build_payload()` and `_resolve_ollama_schema_format()` for `@tool + output_type` was not tracked separately.
- **Exact SDK root cause (`openminion==0.1.25`):**
  1. `openminion/api/agent.py:158-194` (`Agent._build_payload`): builds `{"message", "session_id", "deliver", "inbound_metadata", "allowed_tools", ...}` without attaching `self.output_type.model_json_schema()`.
  2. `openminion/modules/llm/providers/ollama/adapter.py:199-203` (`_resolve_ollama_schema_format`):
     ```python
     def _resolve_ollama_schema_format(request: LLMRequest) -> dict[str, Any] | str | None:
         if not request.tools or not is_schema_only_submit_output_tools(request.tools):
             return None
         schema = request.tools[0].input_schema
         return dict(schema) if isinstance(schema, dict) else "json"
     ```
     Because `is_schema_only_submit_output_tools(request.tools)` returns `False` whenever user `@openminion.tool` functions are present, Ollama receives no `format` JSON schema constraint on the wire.
  3. On `default_channel="console"`, `Agent._run_once` also receives `raw["body"]` prefixed with `"openminion: "` (tracked in `#1022`), so prose replies surface as `AgentOutputValidationError` without any schema-guided retry.
- **Workaround in Release Guard (`src/release_guard/auditor.py:98-124`):** When `AgentOutputValidationError` occurs after real tool calls, Release Guard invokes a same-session formatter turn (`tools=[]`, `session_id=agent.session_id`), letting `qwen3:8b` emit valid `AuditReport` JSON cleanly on the next turn.

### Finding 2 — `openminion verify` (`suite=unit` / `suite=all`) fails unconditionally in PyPI/wheel installs
- **Severity:** Medium (breaks `openminion verify` for every `pip install openminion` user)
- **Upstream issue:** [`openminion/openminion#1023`](https://github.com/openminion/openminion/issues/1023)
- **Tracker check (2026-12-07):** Not found in existing `openminion/openminion` issues.
- **Exact SDK root cause (`openminion==0.1.25`):**
  - `openminion/cli/commands/verify.py:64-72`:
    ```python
    def _resolve_project_root() -> Path:
        return Path(__file__).resolve().parents[4]

    def _run_unit_tests(*, args, project_root: Path) -> int:
        tests_dir = project_root / "tests"
        if not tests_dir.exists():
            print(f"verify unit: tests directory not found: {tests_dir}")
            return 1
    ```
  - Inside a wheel install (`...\.venv\Lib\site-packages\openminion\cli\commands\verify.py`), `parents[4]` resolves to `...\.venv\Lib`, so `tests_dir` becomes `...\.venv\Lib\tests` which does not exist in PyPI wheels.
- **Reproduction:**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\pip.exe install openminion==0.1.25
  .\.venv\Scripts\openminion.exe verify unit
  # Actual (exit code 1):
  # verify unit: tests directory not found: ...\.venv\Lib\tests
  # verify: FAIL suite=unit
  # - unit: fail
  ```
- **Expected behavior:** Detect a packaged wheel install (missing repository `tests/` directory) and report `SKIPPED (packaged wheel install)` with exit code `0` (or require `--repo-root` when running unit tests outside a source checkout).

### Finding 3 — `openminion doctor` reports `FAIL` (`stale_heartbeat_failed`) on a fresh `config init` workspace without a daemon
- **Severity:** Medium (onboarding false alarm)
- **Tracker check (2026-12-07):** Not found in existing `openminion/openminion` issues.
- **Exact SDK root cause (`openminion==0.1.25`):**
  - `openminion/services/supervision/service.py:50-61` evaluates `stale_heartbeat_seconds` against `policy.stale_heartbeat_fail_after_seconds` and emits `posture="failed", reason="stale_heartbeat_failed"` even when the workspace was freshly created via `openminion config init` and the daemon was never started.
- **Reproduction:**
  ```powershell
  .\.venv\Scripts\openminion.exe --home-root .probe_home config init
  .\.venv\Scripts\openminion.exe --home-root .probe_home doctor
  # Actual (exit code 1):
  # doctor: FAIL (ok=22 warn=4 fail=1)
  # [FAIL] supervision.cron_scheduler.primary: failed (stale_heartbeat_failed)
  # [OK] security.filesystem.memory_permissions: POSIX mode-bit permission check skipped on Windows
  ```
- **Expected behavior:** Classify an unstarted background daemon/scheduler as `IDLE` / `INFO` (`daemon not started`) rather than `FAIL`, and emit `WARN` rather than `OK` when Windows ACL checks are skipped.

### Finding 4 — `--demo` requires pre-existing `agents.json`, `setup --json` contradicts `--help`, and Ollama preset defaults to `tool_call_strategy: "fallback"`
- **Severity:** Low–Medium (onboarding & local-tool reliability friction)
- **Tracker check (2026-12-07):** `--demo` behavior with an existing config is tracked in `openminion/openminion#968`; missing-config failure and `setup --json` restriction (`openminion/cli/commands/setup.py:585`) are adjacent onboarding gaps.
- **Reproduction:**
  ```powershell
  openminion --demo --no-interactive --no-progress --home-root .probe_home run "Reply with exact string OK_PROBE"
  # Actual (exit code 1):
  # openminion: config file not found: ...\.probe_home\.openminion\agents.json

  openminion --home-root .probe_home setup --provider ollama --model qwen3:8b --no-chat --json
  # Actual (exit code 1):
  # Setup failed: --json requires --list-providers.
  ```
- **Additional SDK observation:**
  - `openminion/modules/llm/providers/ollama/adapter.py:243-245` defaults `tool_call_strategy` to `LLM_TOOL_CALL_STRATEGY_FALLBACK` (`"fallback"`), whereas switching `providers.ollama.tool_call_strategy = "native"` significantly improved multi-tool calling reliability on `qwen3:8b`.
  - `OpenMinionConfig` is a `@dataclass` serialized via `.to_dict(persistence=True)` (not a Pydantic `BaseModel`); documenting this prominently in the SDK quickstart saves trial-and-error.

---

## 3. Upstream Reports & Fix Status

Following the Hackathon #5 workflow (file original reproducible issues first, wait for maintainer scope confirmation, then submit substantive Fix PRs):

1. **[`openminion/openminion#1023`](https://github.com/openminion/openminion/issues/1023)** — `cli: openminion verify unit fails unconditionally in pip/wheel installs (tests directory not found)` (`openminion/cli/commands/verify.py:64-72`) — **Filed (2026-12-07), ready for Fix PR upon maintainer confirmation.**
2. **[`openminion/openminion#1024`](https://github.com/openminion/openminion/issues/1024)** — `api/ollama: Agent(output_type=BaseModel) does not propagate JSON schema to Ollama when custom @tool functions are attached` (`openminion/api/agent.py:158-194`, `openminion/modules/llm/providers/ollama/adapter.py:199-203`) — **Filed (2026-12-07), ready for Fix PR upon maintainer confirmation.**
