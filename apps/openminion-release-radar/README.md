# OpenMinion Release Radar

**An inspectable Repository Health, Secret Hygiene & Release Readiness Agent built on the `openminion` 0.1.26 Python SDK.**

Built for **Cortensor Hackathon #5** (`OpenMinion 0.1` Builder Round).

- **Standalone Repo:** https://github.com/xieyangbaba-lab/openminion-release-radar
- **Demo Video:** https://x.com/sunxiaochuan31/status/2132480565060538864
- **Target Runtime:** `openminion==0.1.26` (tested live with local Ollama `qwen2.5:3b` on RTX 4070; config-compatible with `cortensor` provider).

---

## Why This Project?

Before shipping an open-source repository or hackathon build, developers repeatedly run ad-hoc scripts to check README/LICENSE presence, test coverage, hardcoded secrets, `TODO`/`FIXME` debt, and manifest metadata. **OpenMinion Release Radar** wraps those deterministic checks into safe, idempotent `@tool` primitives orchestrated by `openminion.Agent` and `APIRuntime` with durable SQLite sessions and policy-enforced tool approvals.

---

## Architecture & OpenMinion 0.1 Workflow

```text
User / CLI (`python -m src.triage_agent <target_dir>`)
   │
   ▼
APIRuntime.from_config_path(".openminion/agents.json")
   ├── SQLite SessionStore + Memory + Diagnostics (`capability_runtime_diagnostics`)
   ├── LLM Provider (`ollama` / `cortensor` / `openai`, native tool calling)
   └── Action Policy Gate (`approval_callback` approves only SAFE_READONLY_TOOLS)
         ├── @tool scan_repository_layout(root_dir)
         ├── @tool scan_code_risks(root_dir)
         └── @tool inspect_manifests(root_dir)
```

---

## Setup & Run Instructions

### 1. Create Python 3.11+ Environment & Install Dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -e .
```

### 2. Initialize OpenMinion Config (Local Ollama or Cortensor)

```bash
openminion --home-root . config init --provider ollama --force
```

In `.openminion/agents.json`, configure `providers.ollama` (we recommend `tool_call_strategy: "native"` and `runtime.tool_selection.schema_exposure: "full"` for 3B–7B local tool-calling models):

```json
"ollama": {
  "base_url": "http://127.0.0.1:11434",
  "model": "qwen2.5:3b",
  "tool_call_strategy": "native",
  "timeout_seconds": 120
}
```

*(To run against Cortensor Router/Portal instead, switch `agents.openminion.provider` to `"cortensor"` and configure `providers.cortensor.base_url` + `CORTENSOR_API_KEY`.)*

### 3. Run Unit Tests & Live Agent

```bash
# Run deterministic unit tests (3/3 passing)
python -m unittest discover -s tests -v

# Run real model-backed OpenMinion audit against any repository
python -m src.triage_agent /path/to/repo --config .openminion/agents.json --model qwen2.5:3b --session radar-final-01 --out sample-output/sollens-triage-report.json

# Inspect persisted SQLite sessions & runtime diagnostics
openminion --home-root . sessions list
openminion --home-root . doctor
```

---

## Verified Real Run Output (`sample-output/sollens-triage-report.json`)

Auditing `D:\谢洋\workspace\sollens` live with `openminion 0.1.26` + `qwen2.5:3b` (`session_id: radar-final-01`):
- **Execution:** `run_state: "completed"`, `tool_calls: 3` (`scan_repository_layout`, `scan_code_risks`, `inspect_manifests`), `tool_errors: 0`, `duration_ms: 65159`
- **Action Policy Approvals:** Every tool call passed through `approval_callback` (`approved: true`)
- **Findings:** Verified `12` scanned files, `test/analyzer.test.js`, MIT license, `0` hardcoded secret pattern hits, and `0` `TODO`/`FIXME` markers.

---

## Hackathon #5 Documentation

- [SDK Workflow](docs/SDK_WORKFLOW.md)
- [Building Blocks Tested](docs/BUILDING_BLOCKS_TESTED.md)
- [What We Learned & Product Feedback](docs/WHAT_WE_LEARNED.md)
