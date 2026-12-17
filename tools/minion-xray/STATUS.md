# Project Status: Minion X-Ray

- **Name:** Minion X-Ray
- **Category:** tools
- **Version:** 0.1.0
- **Status:** Ready for Hackathon #5 Review
- **OpenMinion Target:** 0.1.27
- **Maintainer:** @realhenrylan
- **Last Updated:** 2026-12-17

## Summary

Minion X-Ray is a local X-Ray workbench for OpenMinion agent runs. It combines a transparent streaming LLM proxy, a deterministic context and cache-bust analyzer, a live Interactive Workbench built on the OpenMinion runtime API, and an AI Doctor built on the OpenMinion Agent SDK with structured `DiagnosisReport` output. All offline tests and the live real-model end-to-end verification pass, and the project is ready for Hackathon #5 review.

## Completed Milestones

| Milestone | Scope | Status | Verification |
|---|---|---|---|
| WP-0 | Project scaffolding, shared Pydantic/dataclass contracts (`src/minion_xray/models.py`), environment setup, OpenMinion echo smoke path, and offline mock-provider testing approach | Completed | 80-test offline suite includes OpenMinion smoke and API/model tests; environment findings recorded in `docs/SDK_FINDINGS_LOG.md` |
| WP-1 | SQLite trace store (`TraceStore`), deterministic context segmentation and cache-bust analyzer, 4 health rules, health score, and two offline demo traces | Completed | Analyzer, models, proxy, and API tests pass offline; zero-API-key demo preloads both traces |
| WP-2 | Transparent streaming LLM proxy with per-preset routes, OpenAI Chat/Responses and Anthropic Messages support, SSE usage capture, retry-safe `include_usage` injection, OpenCode Go session injection, secret redaction, and `minion-xray wrap` for external CLI agents | Completed | Proxy streaming/parsing and wrap tests pass offline; live OpenCode Go run captured 15 calls with provider-reported usage |
| WP-3 | OpenMinion 0.1.27 dual-surface integration: Surface 1 `WorkbenchRunner` (`APIRuntime.from_config_path`, `submit_turn`, `TurnChunk` streaming, approval bridge, cancel, runtime diagnostics) and Surface 2 `DoctorWorkflow` (`Agent`, `@tool`, `subagent`, `Handoff`, `approval_callback`, `output_type=DiagnosisReport`, session resume) | Completed | Runtime workbench/doctor tests pass offline; both surfaces verified live against OpenCode Go `deepseek-v4.1-flash` |
| WP-4 | FastAPI server with REST and WebSocket event hub, React + TypeScript + Fluent UI styling + ECharts frontend, native `pywebview` desktop launcher with browser fallback, and prebuilt SPA bundled in `src/minion_xray/static/` | Completed | Backend API/WebSocket tests pass offline; `tsc --noEmit` and Vite production build complete cleanly; prebuilt SPA is bundled |
| WP-5 (T5.1) | Live real-model end-to-end verification: Workbench bug-fix prompt with GUI approvals (`code.patch`, `file.write`, `exec.run`), real cache-bust detection, AI Doctor with both subagents, and approval-gated patch export | Completed | Evidence stored in `docs/demo/verified-run.json`: `run_9705e02ff729`, 15 calls, 96,143 input tokens, 60.0% cache hit ratio, 3 `CACHE_BUST` findings (~21,144 wasted tokens), `health_score: 57`, 7 root causes, 5 recommendations, patch exported |
| WP-5 (T5.2) | Rubric-weighted documentation set: `README.md`, `STATUS.md`, `RELEASE.md`, `docs/BUILDING_BLOCKS_TESTED.md`, `docs/WHAT_WE_LEARNED.md` | Completed | All five documents written in English with verified claims, source references, and working relative links; 0 CJK characters; `pyproject.toml` declares `readme = "README.md"` |

## Verification Snapshot

| Check | Result |
|---|---|
| `uv run --no-sync pytest -q` | 80 passed (offline, no API key required) |
| Clean-environment `uv sync` + `uv run pytest -q` (PyPI `openminion==0.1.27`) | 80 passed; wheel includes all 6 bundled `src/minion_xray/static/*` assets |
| `uv run --no-sync ruff check src tests` | All checks passed |
| Frontend `npm run typecheck` and `npm run build` | Clean |
| Live OpenCode Go E2E (`deepseek-v4.1-flash`) | Verified 2026-12-16; evidence in `docs/demo/verified-run.json` |
| Demo video (`2m 15s`, 1080p, captioned) | Published in release `v0.1.0`: `minion-xray-hackathon5-demo.mp4` |
| Demo mode | `uv run minion-xray demo` preloads two offline traces with zero API keys |

## Known Limitations & Platform Notes

- **Native desktop window on Windows**: `minion-xray start` and `minion-xray demo` open a native `pywebview` window backed by WebView2 on Windows. On macOS/Linux or when WebView2/pywebview is unavailable, the launcher prints a notice and falls back to the default browser; use `--web` explicitly on macOS, Linux, or headless systems.
- **Prebuilt frontend**: Node.js is only required if you rebuild `frontend/`. The production bundle is committed under `src/minion_xray/static/` and included in the wheel artifact.
- **OpenMinion 0.1.27 workarounds**: The integration applies documented workarounds for 0.1.27 behavior, including passing registered tool names (rather than `@tool` callables) to `subagent()`, auto-approving the read-only `transfer_to_*` handoff tools in `approval_callback`, wrapping bound methods before applying `@tool`, keeping JSON output-format mandates out of `Agent(instructions=...)`, setting explicit parent/subagent timeouts (`240s` / `90s`), and handling approval chunks that provide `consent_preview` without structured `args`. Details and source references are in `docs/BUILDING_BLOCKS_TESTED.md` and `docs/SDK_FINDINGS_LOG.md`.
- **Local-only operation**: the server and proxy bind to `127.0.0.1`, and trace/state persists under the local data directory (`data/` by default, gitignored). There is no multi-user authentication layer because the app is designed as a single-user local desktop tool.
- **Windows file handle cleanup**: SQLite database handles and OpenMinion runtime handles can block temporary directory cleanup if not closed. Runtime workers close `APIRuntime` in `finally`, wait for active threads during shutdown, and close `TraceStore` explicitly.

## Next Planned Items

| Item | Description |
|---|---|
| T5.3 | File upstream OpenMinion issues and fix PRs for the 5 reproducible bugs documented in `docs/BUILDING_BLOCKS_TESTED.md`: mid-turn `role="system"` hoisting that busts prompt cache, `subagent()` shared-runtime deadlock with `@tool` callables, `@tool` failing on bound methods, hardcoded `WRITE_SAFE` scope on delegate handoff tools, and `override_system_prompt` leaking into internal closure-gate judge calls |
| T5.4 | Demo video (`2m 15s`, 1080p, captioned) published under release `v0.1.0`, clean-env `uv sync` + PyPI `openminion==0.1.27` verified, and Hackathon #5 entry submitted via `cortensor/community-projects` (`tools/minion-xray/`) |
