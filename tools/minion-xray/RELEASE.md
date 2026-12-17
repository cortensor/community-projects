# Release Notes

## v0.1.0 - 2026-12-16

First public release of Minion X-Ray: a local X-Ray workbench for OpenMinion 0.1.27 agent runs that combines a transparent streaming LLM proxy, a deterministic context and cache-bust analyzer, a live Interactive Workbench, and an OpenMinion AI Doctor.

### Added

#### Transparent Streaming Proxy

- Per-run proxy routes at `/proxy/{preset}/{run_id}/...` auto-bound through isolated per-run `agents.json` configuration; zero manual provider URL edits and no system MITM root CA.
- 8 built-in provider presets: DeepSeek, OpenAI, Anthropic, OpenCode Go, Groq, Ollama, Cortensor, and Custom (OpenAI-compatible).
- Protocol detection and streaming passthrough for OpenAI Chat Completions, OpenAI Responses, and Anthropic Messages with SSE usage, tool-call, and latency accumulation.
- Automatic `stream_options.include_usage` injection for supported upstreams with retry on upstream rejection and per-upstream capability caching.
- Automatic `x-opencode-session` header injection for OpenCode Go / `opencode.ai` upstreams when the client did not send one.
- Secret redaction for sensitive headers, JSON payloads, and credential patterns (`Authorization`, `x-api-key`, `api-key`, `Cookie`, Bearer tokens, `sk-...` keys) before SQLite persistence.
- `minion-xray wrap --preset ... -- <command>` to route external CLI agents through a temporary local proxy and print a trace summary.

#### Context & Cache-Bust Analyzer

- Context segmentation across `system`, `tools`, `user`, `assistant`, `thinking`, `tool_call`, and `tool_result` segments with token estimates, share ratios, content hashes, and previews.
- Char-level longest-common-prefix cache-bust diffing between consecutive calls with divergence section, previous/current snippets, and estimated wasted tokens.
- Four deterministic health rules: `BLOAT_TOOL_OUTPUT`, `CACHE_BUST`, `LOOP_THRASHING`, and `DEAD_WEIGHT_CONTEXT`.
- Health score computation, model pricing table for estimated USD cost, and two offline demo traces for zero-API-key exploration.

#### Dual-Surface OpenMinion 0.1.27 Integration

- **Surface 1 - Interactive Workbench**: `WorkbenchRunner` built on `APIRuntime.from_config_path(..., home_root=..., data_root=...)`, `APIRuntime.submit_turn()`, `RuntimeTurnHandle.stream()` (`status`, `approval`, `final_text` chunks), `RuntimeTurnHandle.resolve_approval()`, `RuntimeTurnHandle.cancel()`, `runtime_posture()`, `tool_inventory_report()`, and session/`thread_id`/`idempotency_key`/`resume` support.
- **Surface 2 - AI Doctor**: `DoctorWorkflow` built on the declarative `openminion.api.Agent` with `output_type=DiagnosisReport`, three `READ_ONLY` `@tool` inspectors (`get_trace_overview`, `get_cache_bust_details`, `get_bloat_and_loop_evidence`), one approval-gated `export_optimization_patch` `@tool`, two `subagent`s (`cache_auditor`, `tool_auditor`) connected through `Handoff`, an `approval_callback` bridged to the GUI, and session `resume` support for follow-up diagnosis.
- Structured `DiagnosisReport` output with JSON recovery fallback for fenced or embedded JSON and persisted OpenMinion session and run identifiers.

#### Local Server, Desktop Workbench & UI

- FastAPI local server with REST endpoints and a WebSocket event hub for proxy, analyzer, workbench, approval, and doctor events.
- React 18 + TypeScript + Vite single-page UI styled with Fluent UI design tokens (`frontend/src/styles/fluent.css`) and ECharts 5 charts: 4 KPI cards, stacked context composition chart, prompt cache hit-rate chart, char-level red/green Cache Bust Diff modal, call list and inspector, findings list, graphical approval cards, diagnostics popover, doctor panel, and settings modal.
- `pywebview` native desktop launcher with automatic browser fallback and `--web` browser-only mode.
- Prebuilt SPA bundled into `src/minion_xray/static/` and included as a wheel artifact.

#### CLI

- `minion-xray start` with `--port`, `--web`, `--demo`, `--data-dir`, `--workspace`, and `--no-browser`.
- `minion-xray demo` preloading the offline demo traces with `--port`, `--web`, `--data-dir`, and `--no-browser`.
- `minion-xray wrap` with `--preset`, `--upstream-base-url`, `--db-path`, and `--title`.
- `minion-xray diagnose <run_id>` with `--db-path`, `--data-dir`, and `--export-patch`, including an interactive terminal approval prompt and a temporary local proxy for standalone diagnosis.

#### Documentation & Evidence

- `README.md`, `STATUS.md`, `RELEASE.md`, `docs/BUILDING_BLOCKS_TESTED.md`, `docs/WHAT_WE_LEARNED.md`, `docs/SDK_FINDINGS_LOG.md`, and `docs/demo/verified-run.json`.
- `pyproject.toml` declares `readme = "README.md"`.

### Fixed

- **Per-preset persistence**: `SettingsStore` stores `preset_configs` per preset (model, upstream base URL, custom label) and per-preset keys in a separate `.secrets.json`, so switching presets preserves each preset's configuration and secrets stay out of `settings.json`.
- **OpenCode Go session header**: the proxy now injects `x-opencode-session` when missing for the `opencode_go` route or any `opencode.ai` upstream, preventing upstream session-header failures.
- **OpenMinion 0.1.27 subagent deadlock**: `DoctorWorkflow` passes registered tool names (derived from the read-only `@tool` declarations) to `subagent()` instead of `@tool` callables, avoiding the cross-thread shared-runtime temporary registration deadlock.
- **Read-only handoff approval friction**: `make_approval_callback()` auto-approves the read-only `transfer_to_cache_auditor` and `transfer_to_tool_auditor` handoff tools without touching `ApprovalHub`, while still routing `export_optimization_patch` and all other writes through graphical approval.
- **`@tool` on bound methods**: `DoctorWorkflow` wraps bound methods in a plain function with `functools.wraps` before applying `@tool`, avoiding attribute-assignment failures on bound methods.
- **Closure-gate collision with structured output**: the JSON schema mandate lives in the user-facing diagnosis prompt instead of `Agent(instructions=...)`, so it does not leak into OpenMinion's internal `brain.closure_gate` judge call.
- **Multi-subagent timeout alignment**: subagents receive `timeout_seconds=90` and the parent Doctor run receives `timeout_seconds=240.0`, completing both handoffs on reasoning-capable models.
- **Approval chunk payload variance**: `WorkbenchRunner` treats structured `args` as optional and falls back to `consent_preview` for the risk summary passed to approval cards.
- **Windows runtime/SQLite cleanup**: runtimes are closed in `finally`, active turns and background doctor threads are cancelled/joined during shutdown, and the SQLite store is closed explicitly to avoid Windows handle-lock cleanup errors.

### Verification

- `uv run --no-sync pytest -q`: **80 passed** offline, no API key required.
- `uv run --no-sync ruff check src tests`: **All checks passed**.
- Frontend: `tsc --noEmit` and Vite production build complete cleanly.
- Live E2E verification (2026-12-16, OpenCode Go preset, `deepseek-v4.1-flash`, OpenMinion 0.1.27), stored in `docs/demo/verified-run.json`:
  - `run_9705e02ff729`: 15 calls, 96,143 input tokens, 4,078 output tokens, 57,728 cached input tokens, 60.0% cache hit ratio, estimated cost $0.008383.
  - 3 real `CACHE_BUST` findings on calls #10, #14, and #15 totaling ~21,144 wasted tokens.
  - AI Doctor diagnosis: `health_score: 57/100`, 7 root causes, 5 prioritized recommendations, both subagents invoked, approval-gated patch exported, OpenMinion session `c93a34d799334c26b0a48aba461ad56f` and run `65cfb0fe977d4eba952f6d9c8eacf096` recorded.
