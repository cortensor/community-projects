# OpenMinion 0.1.25 Building Blocks Tested

All tests below were executed directly against **`openminion==0.1.25`** on **Windows 11 (x64) + Python 3.12.10** inside an isolated `.venv`.

| Building Block | How We Exercised It | Status | Notes / Observed Behavior |
| :--- | :--- | :--- | :--- |
| **`Agent` Context Manager & `Agent.run()`** | Wrapped `Agent(name=..., agent_id="pr_guardian", instructions=..., runtime=..., tools=ALL_TOOLS, session_id=...)` in `with` block and executed turns | **Worked (after workaround)** | Clean ergonomic API, but hit `UnknownProfileError` when `AgentProfileConfig.name` differed from the dict key in `config.agents` (details in `WHAT_WE_LEARNED.md`). |
| **`@tool` Decorator & Scopes (`READ_ONLY` vs write)** | Defined 4 `min_scope="READ_ONLY", idempotent=True` audit tools + 1 write-scoped `write_readiness_report` tool | **Worked** | Clean decorator signature; functions remain directly callable in unit tests while carrying OpenMinion metadata. |
| **Permissions & `approval_callback`** | Passed custom `approval_callback` returning `"allow_once"` or `"deny"` and logged decisions | **Worked** | Safe default-deny in non-interactive shells (`not os.isatty(0)`) + interactive TTY prompt works cleanly. |
| **`OpenMinionConfig` + `StorageConfig` + `AgentProfileConfig`** | Constructed programmatic offline `echo` config + JSON provider config (`agents.example.json`) | **Worked (API surprise)** | `StorageConfig` uses `path=` (not `db_path=`); `AgentProfileConfig` uses `name`/`role`/`provider` (no `id`/`model` fields directly on profile). |
| **`APIRuntime.from_config()` & `from_config_path()`** | Bootstrapped SQLite + Alembic migrations + tool registry programmatically and via config path | **Worked (strict signature)** | `from_config` requires keyword-only `config=`, `home_root=`, and `data_root=` (`Path` objects), unlike `from_config_path(path)` which accepts a single positional string. |
| **Sessions (`session_id`) & SQLite Storage** | Passed explicit `session_id="test-session-01"` into `Agent` and `agent.run()` backed by temp SQLite DB | **Worked** | Automatically runs 10 memory SQLite migrations + Alembic baseline migrations cleanly on fresh directories. |
| **`MemoryBundle`** | Created structured `MemoryBundle(items=[...], metadata={...})` (`memory_bundle.v1`) for Hackathon #5 policy context | **Worked** | Clean dataclass structure; easily serializable into agent system instructions. |
| **Runtime Diagnostics (`APIRuntime` inspection methods)** | Called `list_registered_agents()`, `runtime_posture()`, and `tool_inventory_report()` after turn execution | **Worked** | High visibility into loaded providers (11) and registered tools (106 built-in tools + custom tools). |
| **Error Types (`ProviderError`, `TurnTimeoutError`)** | Imported from top-level `openminion` and wrapped `agent.run(..., timeout_seconds=90.0)` | **Worked** | Clear top-level exports in `openminion.__all__`. |
| **Providers (`echo` + OpenRouter Live Model)** | Tested offline `echo`, free `google/gemma-4-26b-a4b-it:free` (hit upstream `429 RATE_LIMITED`), `nvidia/nemotron-3.5-lightning:free` (`hybrid`), and `nvidia/nemotron-3.5-super-vl:free` (`native`) | **Worked (`native`)** | Live end-to-end run succeeded on OpenRouter `nvidia/nemotron-3.5-super-vl:free` with `tool_call_strategy="native"` (`session_id=hackathon5-live-04`, `run_id=60679b93e10c408c808be2423b73bc48`, `state=completed`, `8/8 READY`). |

## Verification Command
```bash
pytest -v
# Result on Windows 11 + Python 3.12.10 + openminion==0.1.25:
# 7 passed in ~6.9s
```
