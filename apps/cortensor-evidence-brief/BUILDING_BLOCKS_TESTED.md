# OpenMinion `0.1.24` Building Blocks Tested

> **Environment**: Windows 11 (`win32`) · Python `3.14.4` · `openminion==0.1.24` · `pytest==9.2.0`
> **Project**: `cortensor-evidence-brief` (`apps/cortensor-evidence-brief`)
> **Upstream Bug Filed**: [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940)

## Summary Matrix (`8/8` Core Building Blocks Exercised)

| # | OpenMinion `0.1.24` Building Block | How It Is Exercised in `cortensor-evidence-brief` | Status | Notes / Linked Findings |
| :---: | :--- | :--- | :---: | :--- |
| **1** | **`APIRuntime.from_config_path()` & `runtime.close()`** | Bootstraps shared SQLite session store, memory engine, and provider config across primary miner + reviewer subagent + session recall turn, with deterministic `finally: runtime.close()` teardown. | **PASS** | Clean teardown across multi-agent turns; missing-config message could include bootstrap hint (`WHAT_WE_LEARNED.md` #2). |
| **2** | **`@tool(min_scope="READ_ONLY", idempotent=True)`** | 4 dual-mode primary-source tools (`fetch_github_milestone`, `fetch_ibge_sidra_ipca15`, `fetch_rhine_hydrograph`, `compute_yoy_threshold`) tested both directly and via OpenMinion `Agent(tools=...)`. | **PASS** | Preserves `callable(fn) == True` while attaching `tool_decl` and `tool_args_model`. |
| **3** | **`Agent(output_type=EvidenceBrief)`** | Strict Pydantic v2 structured output with nested `QuantitativeCheck` list, URL, UTC timestamp, and directional verdict. | **PASS** | Works reliably when schema is injected into system instructions (workaround for `#853`). |
| **4** | **Bounded Delegation via `subagent(...)`** | Spawns `fact-reviewer` subagent on the same `APIRuntime` (`timeout_seconds=180`) to independently audit the primary `EvidenceBrief` against raw primary-source JSON. | **PASS** | Clean isolation of reviewer prompt from miner instructions while reusing runtime/provider pools. |
| **5** | **Durable `session_id` Persistence & Isolation** | Persists primary turn to SQLite, verifies cross-turn recall via `--verify-recall`, and proves zero bleed between `pytest-iso-a` / `pytest-iso-b` in automated tests. | **PASS** | Verified both in `pytest` and live model-backed `run-trace.json`. |
| **6** | **Provider Configs (`cortensor`, `openai`-compatible local LLM, `echo`)** | Shipped ready-to-run templates in `examples/` for Cortensor Router (`cortensor`), local OpenAI-compatible inference (`llama-server` / Ollama), and offline deterministic CI (`echo`). | **PASS** | `echo` enables fast offline CI; real local `Qwen2.5-1.5B-Instruct` via OpenAI-compatible loopback executes real end-to-end structured JSON + audit turns. |
| **7** | **Action Policy & Read-Only Scope Guardrails** | All 4 tools declare `min_scope="READ_ONLY", idempotent=True` with zero host-exec or write side effects; CSV/JSON artifact persistence happens outside model-callable tools. | **PASS** | Zero unexpected policy prompts when `allow_read_only_without_prompt: true`. |
| **8** | **Diagnostics (`openminion doctor`) & CLI Surface** | Audited `openminion config init`, `openminion doctor`, and `openminion run` on Windows 11 (`cp936`/`gbk`). | **ROUGH EDGES** | Uncovered reproducible `UnicodeEncodeError` crash on Windows non-UTF-8 consoles — filed upstream as [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940). |

## Reproducible Verification Commands

```powershell
# 1. Automated SDK + Math + Subagent + Session Isolation Suite (7/7 passing)
.\.venv\Scripts\pytest.exe -v

# 2. Diagnostics check
.\.venv\Scripts\openminion.exe config init --provider echo
.\.venv\Scripts\openminion.exe doctor

# 3. Live primary-source tool execution across all 4 workflows
.\.venv\Scripts\python.exe -m evidence_brief_agent.cli all --tools-only --out examples/live-run

# 4. Real model-backed Agent + EvidenceBrief + Reviewer Subagent + Session Recall
.\.venv\Scripts\python.exe -m evidence_brief_agent.cli rhine-kaub --config examples/agents.local-openai.json --review --verify-recall --out examples/live-run
```
