# Cortensor PR Guardian (`cortensor-pr-guardian`)

> A lightweight, repeatable **OpenMinion 0.1.25 Python SDK** agent that audits any Cortensor or OpenMinion project directory for **Hackathon #5 & `cortensor/community-projects` PR readiness** — verifying required docs, secret/artifact hygiene, static OpenMinion SDK usage, and offline test health, with approval-gated report generation.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![OpenMinion 0.1.25](https://img.shields.io/badge/OpenMinion-0.1.25-purple.svg)](https://github.com/openminion/openminion)

---

## Why This Agent Exists

Every builder submitting to `cortensor/community-projects` (or shipping an OpenMinion agent) has to double-check the same repeatable release checklist:
- Are `README.md`, `STATUS.md`, `RELEASE.md`, `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `tests/`, `.gitignore`, and MIT license notice present?
- Were any `.env` files, API keys (`sk-`, `gsk_`, `AIza`, `CG-`, `ghp_`), private keys, or SQLite `.db` state files accidentally left in the repo?
- Does the project meaningfully import and use `openminion` (`Agent`, `APIRuntime`, `@tool`, `OpenMinionConfig`) and declare it in `pyproject.toml` / `requirements.txt`?
- Do the offline `pytest` tests pass without external API keys?

**Cortensor PR Guardian** automates this entire workflow inside an OpenMinion agent — and can even audit itself.

---

## How OpenMinion 0.1.25 SDK Is Used

`cortensor-pr-guardian` uses `openminion==0.1.25` as its core execution runtime:

1. **`APIRuntime` + `OpenMinionConfig` (`cortensor_pr_guardian/agent.py`):**
   - Loads any real LLM provider (`groq`, `openrouter`, `cerebras`, `openai`, `anthropic`, `cortensor`, `ollama`) via `APIRuntime.from_config_path("agents.json")`, or falls back to a deterministic offline `echo` config via `APIRuntime.from_config(config=..., home_root=..., data_root=...)`.
2. **Permission-Scoped `@tool` Suite (`cortensor_pr_guardian/tools.py`):**
   - **4 Read-Only Tools (`min_scope="READ_ONLY", idempotent=True`):** `scan_repo_structure`, `audit_secrets_and_hygiene`, `inspect_openminion_usage`, `run_offline_test_suite` — execute without blocking prompts.
   - **1 Write-Gated Tool (`write_readiness_report`):** omits `READ_ONLY` so OpenMinion routes writes through `approval_callback` (`allow_once` vs `deny`).
3. **Sessions, Memory & Runtime Diagnostics:**
   - Reuses `session_id` across follow-up audit turns.
   - Injects a structured `MemoryBundle` containing Cortensor Hackathon #5 rules.
   - Captures `runtime.list_registered_agents()`, `runtime.runtime_posture()`, and `runtime.tool_inventory_report()` via `--diagnostics`.
   - Wraps `ProviderError` and `TurnTimeoutError` for clean CLI diagnostics.

---

## Quickstart (2 Minutes)

### 1. Install (Python 3.11+)
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run Deterministic Offline Tests (Zero API Keys Required)
```bash
pytest -v
```

### 3. Run Offline Smoke Audit (`echo` provider)
```bash
python -m cortensor_pr_guardian audit . --diagnostics
```

### 4. Run With a Real LLM Provider (Groq / OpenRouter / Cortensor / OpenAI)
1. Copy `agents.example.json` to `agents.json` (git-ignored).
2. Set your provider API key in the environment (for example free-tier Groq or OpenRouter):
   ```powershell
   $env:GROQ_API_KEY = "gsk_your_key_here"
   python -m cortensor_pr_guardian audit . --config agents.json --write-report
   ```
3. When the agent proposes calling `write_readiness_report`, OpenMinion invokes `approval_callback` so you can approve (`y`) or deny (`N`) writing `READINESS_REPORT.md` (or pass `--auto-approve-writes` for scripted demos).

---

## Project Layout

```text
cortensor-pr-guardian/
├── cortensor_pr_guardian/
│   ├── __init__.py
│   ├── __main__.py
│   ├── agent.py                 # APIRuntime, Agent, MemoryBundle, approval_callback, diagnostics
│   ├── cli.py                   # CLI entry point (`audit`)
│   └── tools.py                 # 4 READ_ONLY audit tools + 1 write-gated report tool
├── tests/
│   └── test_guardian.py         # 7 deterministic offline tests (tools + OpenMinion echo runtime)
├── agents.example.json          # Provider config template (Groq / OpenRouter / Cortensor)
├── pyproject.toml
├── requirements.txt
├── BUILDING_BLOCKS_TESTED.md    # Verified OpenMinion 0.1.25 building-block test matrix
├── WHAT_WE_LEARNED.md           # Actionable SDK feedback, bugs & repros
├── STATUS.md
├── RELEASE.md
└── LICENSE                      # MIT
```

---

## Demo Video

- **YouTube Demo (1m30s, real OpenRouter model-backed run + 7/7 offline tests):** https://youtu.be/L_9KWJai8Pg

## License

MIT — see [LICENSE](LICENSE).
