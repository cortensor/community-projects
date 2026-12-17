# Minion X-Ray

**A local X-Ray workbench for OpenMinion agent runs: see every token, catch prompt-cache busts, and let an OpenMinion AI Doctor diagnose the waste.**

![OpenMinion 0.1.27](https://img.shields.io/badge/OpenMinion-0.1.27-blue)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![React + Fluent UI + ECharts](https://img.shields.io/badge/UI-React%20%2B%20Fluent%20UI%20%2B%20ECharts-0F6CBD)
![pywebview desktop](https://img.shields.io/badge/Desktop-pywebview-2EA043)
![80 offline tests](https://img.shields.io/badge/Tests-80%20offline%20passing-brightgreen)

---

## The Problem

Multi-turn agents silently pay a **compound context tax**. An oversized tool output is not paid for once; it is re-sent in the prompt on every subsequent turn. A single edit near the front of the prompt silently invalidates the provider's prompt cache, and the hit rate can fall from 90%+ to 0% in one call. Standard terminal logs hide both effects. You see a long conversation, not the line item on your bill.

Minion X-Ray makes that cost visible in real time, on the same screen where the agent is working, without changing how OpenMinion connects to providers.

---

## What Minion X-Ray Does (Zero Manual URL Editing)

When you start a live turn or run the AI Doctor, Minion X-Ray writes an isolated per-run `agents.json` whose provider `base_url` already points at its own local proxy route (`/proxy/{preset}/{run_id}/...`), with per-run `home_root` and `data_root`. You never edit a provider URL by hand, and no system-wide MITM root CA is installed.

```mermaid
flowchart LR
    subgraph LEFT["Left Pane - Surface 1"]
        WB["OpenMinion Interactive Workbench\nAPIRuntime.submit_turn and TurnChunk stream\nAllow Once / Deny cards, cancel, diagnostics"]
    end
    subgraph PROXY["Transparent Local Proxy"]
        ROUTES["Per-run route: /proxy/preset/run_id\nisolated agents.json, zero manual URL edits"]
        PRESETS["8 presets, SSE usage capture, secret redaction\nOpenAI, Anthropic, DeepSeek, OpenCode Go,\nGroq, Ollama, Cortensor, Custom"]
        ROUTES --> PRESETS
    end
    subgraph RIGHT["Right Pane - Surface 2"]
        XR["Real-time X-Ray Profiler\n4 KPI cards, ECharts charts,\nchar-level Cache Bust Diff, 4 health rules"]
        DOCTOR["OpenMinion AI Doctor\nAgent + 3 READ_ONLY tools + export patch tool\ncache_auditor and tool_auditor subagents\noutput_type=DiagnosisReport"]
    end
    WB -->|"OpenMinion runtime traffic"| ROUTES
    PRESETS -->|"streamed LLM responses"| WB
    PRESETS -->|"captured calls + findings"| XR
    XR -->|"structured trace evidence"| DOCTOR
    DOCTOR -->|"approval-gated patch export"| XR
```

### Left Pane (Surface 1): OpenMinion Interactive Workbench

Built directly on the OpenMinion 0.1.27 runtime API:

- `APIRuntime.from_config_path(..., home_root=..., data_root=...)` boots an isolated runtime per turn or diagnosis.
- `APIRuntime.submit_turn()` starts a non-blocking turn; `RuntimeTurnHandle.stream()` forwards `TurnChunk` events (`status`, `approval`, `final_text`) over WebSocket to the UI.
- Approval requests render as graphical **Allow Once / Deny** cards and are answered through `RuntimeTurnHandle.resolve_approval()`.
- Cancel stops an active turn and denies its pending approvals through `RuntimeTurnHandle.cancel()`.
- A runtime diagnostics popover exposes `runtime_posture()` and `tool_inventory_report()`.
- Session continuity uses `session_id`, `idempotency_key`, `thread_id` metadata, and the `resume` flag.

### Transparent Local Proxy

- Auto-bound `/proxy/{preset}/{run_id}/...` routes, backed by an isolated per-run `agents.json` (zero manual URL edits, zero system MITM root CA).
- Supports 8 built-in presets: DeepSeek, OpenAI, Anthropic, OpenCode Go (automatic `x-opencode-session` injection when missing), Groq, Ollama, Cortensor, and Custom (OpenAI-compatible).
- Speaks OpenAI Chat Completions, OpenAI Responses, and Anthropic Messages, streaming SSE bytes through unchanged while accumulating usage, tool calls, and latency.
- Requests provider-side usage through `stream_options.include_usage` where supported, with automatic retry on upstream rejection.
- `minion-xray wrap --preset ... -- <command>` points external CLI agents at a temporary local proxy for the same capture pipeline.

### Right Pane (Surface 2): Real-Time X-Ray Profiler + OpenMinion AI Doctor

- **4 KPI cards**: Total Tokens (Input / Output), Prompt Cache Hit Rate, Estimated Cost (USD), and Health Score / Findings.
- **ECharts visualizations**: stacked context composition per call and prompt cache hit-rate trend.
- **Char-level LCP Cache Bust Diff modal**: shows the longest common prefix offset, the diverging section, and red/green snippets for the previous and current call.
- **4 deterministic health rules** (`src/minion_xray/analyzer/rules.py`):

| Rule | Trigger | What It Surfaces |
|---|---|---|
| `BLOAT_TOOL_OUTPUT` | A `tool_result` segment is at least 35% of a call or at least 3,000 estimated tokens | Oversized tool output flooding context |
| `CACHE_BUST` | Cache hit rate drops by at least 25 points, or drops to 0% from a positive rate | Prefix mutation with char-level diff and estimated wasted tokens |
| `LOOP_THRASHING` | 3 or more consecutive rounds repeat the same tool call with identical arguments | Stuck tool-call loop |
| `DEAD_WEIGHT_CONTEXT` | A tool result of at least 1,500 tokens is resent across 3 or more consecutive rounds | Repeatedly billed context that should be summarized or dropped |

- **OpenMinion AI Doctor**: a declarative `openminion.api.Agent` with `output_type=DiagnosisReport`, three `READ_ONLY` `@tool` functions (`get_trace_overview`, `get_cache_bust_details`, `get_bloat_and_loop_evidence`), one approval-gated `export_optimization_patch` `@tool`, two `subagent`s (`cache_auditor`, `tool_auditor`) via `Handoff`, an `approval_callback` bridged to the GUI, and session `resume` support for follow-up diagnosis.

---

## Real-Model Proof Point ("X-Ray'ing OpenMinion Itself")

> **Verified live run** (`docs/demo/verified-run.json`, 2026-12-16): OpenMinion 0.1.27 through the OpenCode Go preset, model `deepseek-v4.1-flash` (`run_9705e02ff729`).
>
> - **15 LLM calls**, **96,143 input tokens**, **4,078 output tokens**, **57,728 cached input tokens** (**60.0% cache hit ratio**), estimated cost **$0.008383**.
> - Minion X-Ray caught **3 real prompt-cache busts inside OpenMinion 0.1.27 itself** totaling **~21,144 wasted tokens**:
>   - Call #10: hit rate `92.6% -> 64.5%`, ~5,249 wasted tokens (`system` divergence at char 5,261).
>   - Call #14: hit rate `94.7% -> 51.8%`, ~6,750 wasted tokens (`tools[0]` divergence at char 7,617).
>   - Call #15: hit rate `51.8% -> 0%`, ~9,145 wasted tokens (`system` divergence at char 0, critical).
> - Root cause traced to mid-turn `Message(role="system", ...)` nudges inserted by BrainLoop (`iteration/helpers.py:385-392`, `plan_control.py:339`, `budget_control.py:626-667`) being unconditionally hoisted into the leading `system` prompt across all providers by `split_system_and_conversation()` (`openminion/modules/llm/client_call.py:388-400`, called at `services/brain/client.py:229-252`) and `provider_request_payload()` (`client_call.py:338`) — even when `collapse_system_messages=False` (as on DeepSeek).
> - The **OpenMinion AI Doctor** invoked both subagents (`cache_auditor`, `tool_auditor`), diagnosed **`health_score: 57/100`** with **7 root causes** and **5 prioritized recommendations**, and exported a concrete optimization patch after graphical approval of `export_optimization_patch`.
> - Doctor session `c93a34d799334c26b0a48aba461ad56f`; Doctor run `65cfb0fe977d4eba952f6d9c8eacf096`.
> - Workbench approvals exercised live: `code.patch`, `file.write`, and `exec.run`.

---

## Quickstart (Reproducible in 60 Seconds)

### Prerequisites

- **Python 3.11+** and **uv**.
- **Node.js** is only needed if you rebuild `frontend/`; the prebuilt single-page app is bundled in `src/minion_xray/static/` and included in the wheel.

### Zero-API-Key Instant Demo

```powershell
uv sync
uv run minion-xray demo
```

`minion-xray demo` preloads two offline demo traces and starts the local server. On Windows it opens a native `pywebview` window (WebView2); if the native window is unavailable, it prints a notice and falls back to your default browser automatically.

For macOS, Linux, headless machines, or an explicit browser window:

```powershell
uv run minion-xray demo --web
```

Add `--no-browser` to print the local URL without launching a window.

### Live Mode with a Real LLM

```powershell
uv run minion-xray start
```

1. Open **Settings**, pick any preset (`OpenCode Go`, `DeepSeek`, `OpenAI`, `Anthropic`, `Groq`, `Ollama`, `Cortensor`, or `Custom`), and paste your API key. You can also override the model, upstream base URL, workspace directory, and permission mode (`ask`, `read_only`, or `workspace_auto`).
2. In the left **Workbench** pane, send a prompt. Tool actions that need permission appear as **Allow Once / Deny** cards; live token, cache, and context updates arrive in the right **X-Ray** pane as calls complete.
3. Click **Run AI Doctor** to have the OpenMinion agent delegate to `cache_auditor` and `tool_auditor`, then produce a structured `DiagnosisReport`. Approve `export_optimization_patch` when you want the patch written under `<workspace>/.minion-xray-patches/`.

### CLI Commands

| Command | What It Does | Example |
|---|---|---|
| `minion-xray start` | Launch the local server and desktop window (`--port`, `--web`, `--demo`, `--data-dir`, `--workspace`, `--no-browser`) | `uv run minion-xray start --port 8787` |
| `minion-xray demo` | Launch with the two offline demo traces preloaded (`--port`, `--web`, `--data-dir`, `--no-browser`) | `uv run minion-xray demo --web` |
| `minion-xray wrap` | Run an external CLI through a temporary local proxy and print a trace summary (`--preset`, `--upstream-base-url`, `--db-path`, `--title`, command after `--`) | `uv run minion-xray wrap --preset openai -- your-cli --prompt "hi"` |
| `minion-xray diagnose` | Run the AI Doctor on one stored run and print `DiagnosisReport` JSON (`run_id`, `--db-path`, `--data-dir`, `--export-patch`) | `uv run minion-xray diagnose run_9705e02ff729 --export-patch` |

In `minion-xray diagnose`, approval prompts are shown on stderr when stdin is an interactive TTY; in a non-interactive shell, pending approvals are denied automatically.

---

## Verification & Tests

```powershell
# Offline backend suite (80 tests, no API key required)
uv run pytest -q

# Lint
uv run ruff check src tests
```

Frontend rebuild (only needed after changing files in `frontend/`):

```powershell
cd frontend
npm ci
npm run typecheck
npm run build
```

Vite writes the production bundle to `../src/minion_xray/static/`, which is served directly by the local FastAPI app and bundled as a wheel artifact. Backend tests cover the data models, proxy forwarding and usage parsing, deterministic analyzer rules and cache-bust diffing, storage/API/WebSocket behavior, runtime config bridge and workbench/doctor workflows with offline fakes, and the OpenMinion echo smoke path.

---

## Documentation Map

| Document | What It Covers |
|---|---|
| [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md) | Coverage matrix of every OpenMinion 0.1.27 building block we integrated, what worked, rough edges, and 5 reproducible bugs with source locations |
| [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md) | Engineering retrospective and prioritized, actionable feedback for OpenMinion 0.1.x and Cortensor maintainers |
| [docs/SDK_FINDINGS_LOG.md](docs/SDK_FINDINGS_LOG.md) | Raw findings log with the 11 verified OpenMinion 0.1.27 findings, reproduction steps, source line references, and workarounds |
| [docs/demo/verified-run.json](docs/demo/verified-run.json) | Full verified live E2E evidence: 15 calls, 3 `CACHE_BUST` findings, and the stored `DiagnosisReport` |
| [STATUS.md](STATUS.md) | Milestones completed, known limitations and platform notes, and next planned items |
| [RELEASE.md](RELEASE.md) | `v0.1.0` changelog and verification summary |

---

## Security & Privacy

- **Separate secret storage**: API keys are stored in `.secrets.json` inside the gitignored data directory, never in `settings.json`. Settings responses expose only `ProviderSettingsView` and `PresetProfileView` with masked keys (`api_key_masked`, `has_api_key`).
- **Redaction before persistence**: request headers, request bodies, and free-text credential patterns (`Authorization`, `x-api-key`, `api-key`, `Cookie`, Bearer tokens, `sk-...` keys) are masked by `src/minion_xray/proxy/redact.py` before traces are written to SQLite.
- **Local-only proxy**: the proxy binds to `127.0.0.1`, forwards per-preset routes, and installs no global MITM root CA or system certificate.
- **Export confinement**: `export_optimization_patch` normalizes and validates the target path so patch files can only be written inside `<workspace>/.minion-xray-patches/`.

---

## Demo Video

- **Hackathon #5 Demo Video (2m 15s, 1080p, captioned):** [minion-xray-hackathon5-demo.mp4](https://github.com/realhenrylan/minion-xray/releases/download/v0.1.0/minion-xray-hackathon5-demo.mp4) (attached to [release `v0.1.0`](https://github.com/realhenrylan/minion-xray/releases/tag/v0.1.0))
