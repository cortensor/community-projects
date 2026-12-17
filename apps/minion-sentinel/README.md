# Minion Sentinel

**OpenMinion 0.1 Release & PR Sentinel for Cortensor Hackathon #5**

`minion-sentinel` is a repeatable, inspectable release-readiness and PR audit agent built on the **OpenMinion 0.1 Python SDK**. Given any local repository or git diff, it:

1. Runs bounded **read-only inspection `@tool`s** (`inspect_repo_tree`, `inspect_git_diff`, `scan_secrets`, `check_openminion_compliance`, `run_repo_tests`).
2. Loads an admitted repository **Skill** (`.agents/skills/cortensor-audit/SKILL.md`) and recalls prior repository findings via **`openminion.MemoryBundle`**.
3. Produces a **Pydantic-validated `AuditReport`** (`output_type=AuditReport`) via **`openminion.Agent`**.
4. Spawns an isolated, read-only **`subagent(...)` verifier** (`SubagentVerification`) to double-check claims against actual repository evidence.
5. Streams an executive summary via **`APIRuntime.submit_turn()`** (`TurnChunk`, `TurnResponse`, `TurnTelemetry`, `TurnError`).
6. Gates filesystem writes (`write_audit_report` -> `RELEASE_AUDIT.md`) behind OpenMinion's **Action Policy (`REQUIRE_CONFIRM`)** and **`approval_callback`**, supporting `prompt`, `allow_once`, `deny`, and `pause` + `session_id` / `resume=True`.

## Setup

Requires **Python 3.11+**.

```powershell
cd minion-sentinel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

On macOS/Linux:

```bash
cd minion-sentinel
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Configure a Model Provider

`minion-sentinel` stays provider-neutral through OpenMinion configuration. Pick any supported preset:

### Cortensor Portal / Router (Recommended when access is enabled)

```powershell
$env:CORTENSOR_API_KEY = "your-key"
openminion setup --provider cortensor-portal --model oss-20b --no-chat
# or direct router:
openminion setup --provider cortensor-router --model gpt-oss-20b --no-chat
```

### Gemini / OpenAI / OpenRouter / Local Ollama

```powershell
$env:GEMINI_API_KEY = "your-key"
openminion setup --provider gemini --model gemini-3.6-flash --no-chat

# Verify provider readiness with one bounded turn:
openminion doctor --check-turn
```

## Run an Audit

### 1. Offline deterministic scan (no LLM key required)

```powershell
minion-sentinel scan-local .\fixtures\sample_hackathon_repo
```

### 2. Full model-backed OpenMinion 0.1 audit

```powershell
# Audit the sample repo, verify via subagent, stream summary, and prompt before writing RELEASE_AUDIT.md:
minion-sentinel audit .\fixtures\sample_hackathon_repo --write-report --approval prompt --session demo-1

# Resume the same OpenMinion session/thread and allow one write:
minion-sentinel audit .\fixtures\sample_hackathon_repo --write-report --approval allow_once --session demo-1 --resume
```

### 3. Verify the repository Skill with OpenMinion CLI

```powershell
openminion skill test .\.agents\skills\cortensor-audit
```

## Run Tests

```powershell
pytest -q
```

## Hackathon Docs & Upstream Bug Reports

- [BUILDING_BLOCKS_TESTED.md](./BUILDING_BLOCKS_TESTED.md) — Exact mapping of all 10 OpenMinion 0.1 building blocks tested, live-verified behavior, and rough edges.
- [WHAT_WE_LEARNED.md](./WHAT_WE_LEARNED.md) — Actionable product feedback and reproducible bug notes for OpenMinion & Cortensor.
- Upstream bug reports filed during testing:
  - [openminion/openminion#1087](https://github.com/openminion/openminion/issues/1087) (`bridge._decode_bridge_json_like()` mutating `ClosureJudgment.final_answer` from `str` to `dict`)
  - [openminion/openminion#1088](https://github.com/openminion/openminion/issues/1088) (`openminion doctor --json` emitting non-JSON output on missing config and `--check-turn`)
