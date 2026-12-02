# MinionCheck — Cortensor Hackathon #5

**MinionCheck** is a Python-first repository & hackathon readiness auditor built with the **OpenMinion `0.1.x` Python SDK**. It inspects any local repository for structure, secret hygiene (`.env` and hardcoded API key leaks), Cortensor Hackathon #5 README checklist completeness, and `pytest` health, returning a validated `TriageReport` and supporting follow-up Q&A on a durable session.

---

## OpenMinion SDK Workflow

1. **Tool Registration (`@tool`)**: Four read-only, idempotent tools (`scan_repository_structure`, `check_secret_hygiene`, `check_submission_checklist`, `run_pytest_suite`) are decorated with `@tool(min_scope="READ_ONLY", idempotent=True)`.
2. **Forced First Tool + Streaming (`Agent.run_stream`)**: `run_audit()` initializes `openminion.Agent` with `forced_tools=["scan_repository_structure"]` and streams live progress events via `on_delta`.
3. **Structured Output (`output_type=TriageReport`)**: Responses are validated against a Pydantic `TriageReport` schema, with explicit handling for `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError`.
4. **Durable Sessions (`session_id`)**: `minioncheck ask "..."` resumes the same `session_id` so the user can ask follow-up questions about the audit.
5. **Bounded Subagent Delegation (`subagent`)**: Passing `--deep` launches a read-only `security_reviewer` subagent for a focused secret-hygiene second pass.

---

## Setup & Run Instructions

### 1. Create Virtual Environment & Install

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

### 2. Configure a Free Model Provider

Pick any supported provider (no paid subscription required):

**Option A — Google AI Studio (Free Tier)**
```powershell
$env:GEMINI_API_KEY = "your-free-gemini-key"
openminion setup --provider gemini --model gemini-3.5-flash-lite --no-chat
```

**Option B — OpenRouter (Free `:free` Models)**
```powershell
$env:OPENROUTER_API_KEY = "your-free-openrouter-key"
openminion setup --provider openrouter --model meta-llama/llama-3.3-70b-instruct:free --no-chat
```

**Option C — Local Ollama (Offline, Zero Keys)**
```powershell
ollama pull llama3.1
openminion setup --provider ollama --model llama3.1 --no-chat
```

Verify your provider before running:
```powershell
openminion doctor --check-turn
```

### 3. Run MinionCheck (Working Example)

Audit this repository (or any other local repo):
```powershell
minioncheck audit . --deep
```

Ask a follow-up question in the same session:
```powershell
minioncheck ask "Which finding should I fix first before submitting?"
```

Run the unit test suite:
```powershell
pytest -v
```

---

## Demo Video

- **Demo Video (1:01, 720p MP4):** [`demo/minioncheck_demo.mp4`](demo/minioncheck_demo.mp4) — walks through `pytest -v` (6/6 passing), live `minioncheck audit .` with `gemini-3.5-flash-lite` streaming tool calls and `TriageReport` output, and `minioncheck ask` durable session follow-up.

---

## Building Blocks Tested

| OpenMinion Building Block | What We Used | What Worked | What Did Not / Rough Edges |
| :--- | :--- | :--- | :--- |
| **Python SDK `Agent`** (`openminion.Agent`) | Context-managed `with Agent(...) as agent:` with `instructions`, `tools`, `forced_tools`, `session_id` | Clean, minimal API; `forced_tools` reliably triggers the first inspection tool | `Agent` requires a configured default provider via `openminion setup` before first run |
| **Decorated Tools** (`@tool`) | `@tool(min_scope="READ_ONLY", idempotent=True)` on 4 Python functions | Automatic schema generation from type hints + docstrings; easy to unit test directly | Windows path strings in tool args benefit from explicit `.expanduser().resolve()` normalization |
| **Structured Output** (`output_type`) | Pydantic `TriageReport` model passed to `Agent(..., output_type=TriageReport)` | Cleanly parses and validates `result.output` into typed Pydantic models once the prompt specifies the exact JSON schema | Smaller/free models (e.g., `gemini-3.5-flash-lite`) fall back to Markdown prose if `instructions` don't include the explicit JSON keys |
| **Streaming Progress** (`agent.run_stream`) | `on_delta` callback printing tool call & turn lifecycle events | Smooth real-time visibility into which tool the agent is invoking | Event dict keys vary slightly (`kind` vs `type`), requiring defensive `.get()` checks |
| **Subagent Delegation** (`subagent()`) | `subagent(parent, name="security_reviewer", tools=[check_secret_hygiene])` | Clean bounded second-pass security review without polluting parent toolset | Adds an extra model turn latency when `--deep` is enabled |
| **Error Handling & Diagnostics** | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`, `openminion doctor` | Explicit exception classes make CLI failure messages actionable | `openminion doctor --check-turn` is essential to catch missing provider config early |

---

## What We Learned

1. **Provider-neutral SDK design is a major strength:** Writing the agent once with `openminion.Agent` lets builders switch between local Ollama, free-tier Gemini/OpenRouter, or Cortensor Portal (`--provider cortensor-portal`) via `openminion setup` without changing a single line of Python.
2. **Policy metadata on `@tool` (`min_scope`, `idempotent`)** encourages safe-by-default agent design—auditing tools stay strictly `READ_ONLY` while still giving the model full filesystem inspection capabilities.
3. **Actionable feedback for OpenMinion:**
   - Having a built-in `Agent(..., provider=...)` or env-auto-detection fallback for quickstarts (when `GEMINI_API_KEY` or `OPENAI_API_KEY` is set without running `openminion setup` first) would reduce onboarding friction for first-time hackathon builders.
   - Standardizing `on_delta` event payload schemas (e.g., always populating `kind` and `tool_name`) would make custom progress UIs easier to write.
