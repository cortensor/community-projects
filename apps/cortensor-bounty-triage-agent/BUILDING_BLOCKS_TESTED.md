# OpenMinion 0.1.27 Building Blocks Tested

| Building Block | API / Feature | Status | Evidence & Notes |
|---|---|---|---|
| **Config Loader** | `OpenMinionConfig.from_dict(...)` | ⚠️ Partial (Bugs Found) | Works once `runtime`, `agents.default`, and `providers.openai.model` are explicitly populated. Found contradictory legacy error message (`payload.py:86-90`) and silent drop of `agents.default.model` (see `repro_sdk_finding.py`). |
| **Embedded Runtime** | `APIRuntime.from_config(config=..., home_root=..., data_root=...)` | ✅ Worked | Cleanly boots 106 built-in tools, Alembic SQLite migrations, and session/memory stores. Keyword-only arguments; requires explicit `runtime.close()`. |
| **Turn Execution** | `runtime.run_turn(payload={"message": ...})` | ✅ Worked | Executed real OpenAI-compatible HTTP `POST /v1/chat/completions` calls (`HTTP 200 OK`) with full session persistence and `ASPM-05` prompt composition metrics. |
| **Tool Scoping** | `@tool(min_scope="READ_ONLY", idempotent=True)` | Tested offline | [Registry checks](repro_tool_registry.py) preserve all 10 fields of the GitHub fixture and reproduce [#1233](https://github.com/openminion/openminion/issues/1233) and [#1234](https://github.com/openminion/openminion/issues/1234) with diagnostic tools. The host invokes the decorated tool directly using GET requests. Model-directed tool selection and runtime permission enforcement were not tested. |
| **Structured Output** | `Agent(..., output_type=TriageReport)` + Pydantic v2 | ✅ Worked | The host uses Pydantic to validate `TriageReport` JSON verdicts (`GO` / `SKIP` / `NEEDS_INFO`) on live GitHub issues (`#274` and `#541`). |
| **SQLite Session & Memory** | Local SQLite storage + Alembic v1–v10 migrations | ✅ Worked | Automatically created and migrated `.openminion/home` and `.openminion/data` on Windows 11 + Python 3.12 with zero manual DB setup. |
