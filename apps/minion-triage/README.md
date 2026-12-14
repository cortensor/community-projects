# MinionTriage

**Deterministic GitHub Issue Triage, File-Reference Verification, Reproduction Checklist & Minimal `pytest`/`vitest` Test-Stub Agent — built on the [OpenMinion 0.1](https://github.com/OpenMinion/openminion) Python SDK for Cortensor Hackathon #5.**

![OpenMinion](https://img.shields.io/badge/OpenMinion-0.1.24-blue)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![License](https://img.shields.io/badge/License-MIT-green)

## Demo Video

- **Live Model Demo (1–5 min, real Gemini run on OpenMinion 0.1.24):** https://youtu.be/J4duOZeUgxs

---

## Why MinionTriage?

Engineering teams waste hours triaging bug reports that reference renamed/deleted files, omit reproduction checklists, or lack a runnable failing test stub. **MinionTriage** turns any live GitHub issue URL or local bug report JSON into an evidence-grounded Markdown triage report, structured JSON execution telemetry, and a minimal `pytest` or `vitest` reproduction stub—exercising OpenMinion 0.1's real runtime stack end-to-end with strict read/write permission boundaries.

---

## OpenMinion 0.1 SDK Workflow

```mermaid
flowchart LR
    A["GitHub Issue URL\nor Local Bug JSON"] --> B["APIRuntime\n(Isolated home/data roots\n+ Diagnostics)"]
    B --> C["Stage 1: Triage Agent\nAgent.run_stream()\n+ @tool(READ_ONLY)\n+ forced_tools\n-> TriageClassification"]
    C --> D["Stage 2: Bounded Subagent\nsubagent(timeout_seconds=90)\n+ isolated context\n-> ReproPlan (pytest/vitest)"]
    D --> E["Stage 3: Policy-Gated Handoff\nHandoff(target=stub_writer)\n+ @tool(WRITE_SAFE)\n+ approval_callback"]
    E --> F["Stage 4: Typed Stream\nAPIRuntime.submit_turn()\nTurnChunk iterator\n-> Executive Brief + Telemetry"]
```

1. **Ingestion (`github_ingest.py`)**: Fetches live GitHub issues via the GitHub REST API (`https://github.com/<owner>/<repo>/issues/<number>`) or loads local bug report JSON fixtures (`fixtures/issues/*.json`), extracting candidate file paths and symbols.
2. **Isolated Runtime & Diagnostics (`runtime_config.py`, `workflow.py`)**: Bootstraps a single application-owned `APIRuntime` with isolated `home_root`/`data_root` SQLite storage (never polluting `~/.openminion`) and captures `runtime.runtime_posture()` + `runtime.tool_inventory_report()`.
3. **Stage 1 — Classification & Repository Verification (`Agent.run_stream` + `READ_ONLY` `@tool`)**: Runs `triage_classifier` with three workspace-confined `@tool(min_scope="READ_ONLY", idempotent=True)` tools (`inspect_repo_tree`, `verify_file_reference`, `read_code_excerpt`), `forced_tools=["verify_file_reference"]`, and Pydantic `output_type=TriageClassification`. Confirmed files and stale/missing references are verified directly against the target repository.
4. **Stage 2 — Bounded Reproduction & Test Stub (`subagent()`)**: Delegates reproduction design to a bounded `subagent()` (`repro_planner`) with an isolated context, narrowed tool allowlist (`[read_code_excerpt]`), explicit `timeout_seconds`, and Pydantic `output_type=ReproPlan` (automatically selecting `pytest` for Python targets and `vitest` for TypeScript/JS targets).
5. **Stage 3 — Policy-Gated Disk Write (`Handoff` + `WRITE_SAFE` `@tool` + `approval_callback`)**: Routes persistence through a `Handoff(target=stub_writer)` and a default-scoped `WRITE_SAFE` `@tool` (`write_test_stub`). In default dry-run mode, `approval_callback` returns `False` and OpenMinion's ActionPolicy blocks all disk writes. Passing `--approve-write` returns `allow_once` and writes the minimal test stub into `--output-dir`.
6. **Stage 4 — Typed Iterator Streaming (`APIRuntime.submit_turn()`)**: Reuses the shared SQLite `session_id` to stream typed `TurnChunk` events via `RuntimeTurnHandle.stream()`, resolves `TurnResponse` + `TurnTelemetry`, and exports both Markdown (`examples/live-run-output.md`) and JSON telemetry (`examples/live-run-telemetry.json`).

> **Provider Validation Status:** Validated live on Gemini via OpenMinion 0.1.24; Cortensor Portal profile configured but untested pending access (not penalized per Hackathon #5 rules).

---

## Reproducible Setup & Quick Start

### Prerequisites
- Python **3.11+** (verified on Python 3.12.10 on Windows 11)
- `git`

### 1. Install
```powershell
cd cortensor-minion
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

On macOS / Linux:
```bash
cd cortensor-minion
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps
```

### 2. Verify OpenMinion 0.1 Installation & Providers
```powershell
.\.venv\Scripts\minion-triage.exe doctor
.\.venv\Scripts\minion-triage.exe list-fixtures
```

### 3. Run with a Real Hosted Model (Cortensor Portal / Gemini / OpenRouter / OpenAI)
Copy `.env.example` to `.env` and set **one** API key:
```powershell
copy .env.example .env
# Set CORTENSOR_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, or OPENAI_API_KEY in .env
```

Run against a bundled bug fixture or any live public GitHub issue URL:
```powershell
# Cortensor Portal (encouraged Hackathon #5 hosted path, oss-20b)
.\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider cortensor-portal --approve-write

# Google Gemini (free tier via OpenAI-compatible preset)
.\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider gemini --approve-write

# Windows 1-click live Gemini demo runner (runs doctor + live --provider gemini --approve-write)
.\RUN-DEMO.bat

# OpenRouter
.\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_cart_coupon_stack.json --repo fixtures\sample-repo --provider openrouter --approve-write

# Live public GitHub issue URL against any local repo checkout
.\.venv\Scripts\minion-triage.exe run https://github.com/openminion/openminion/issues/236 --repo path\to\openminion --provider gemini
```

### 4. One-Command Offline Verification — Demo Mode Replay (Zero API Keys Required)
`--provider local-replay` starts an in-process OpenAI-compatible HTTP replay server (`127.0.0.1:<ephemeral_port>/v1/chat/completions`) that returns deterministic canned responses so OpenMinion's **real** `OpenAIProvider`, `APIRuntime`, `BrainRunner`, `ToolRegistry`, `ActionPolicy`, `subagent()`, `Handoff`, and SQLite sessions execute end-to-end offline (explicitly labeled `DEMO MODE: local-replay canned responses (no real model inference)` in both CLI output and generated Markdown reports):

```powershell
# Dry-run: OpenMinion ActionPolicy DENIES write_test_stub
.\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider local-replay

# Approved run: approval_callback returns allow_once and persists the pytest stub
.\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider local-replay --approve-write
```

### 5. Run the Full Test Suite (19 Tests)
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
All **19** `pytest` tests cover unit ingestion/tool confinement (11 tests), 4 full end-to-end OpenMinion 0.1.24 workflow scenarios (Python dry-run deny, Python approved write + Demo Mode header check, TypeScript/Vitest stub, P0 security triage), and 4 minimal proofs of upstream SDK findings (`openminion==0.1.24` pinned).

### Saved Execution Artifacts
- **Real Live Model Run (`--provider gemini`, `gemini-3.5-flash-lite` via OpenMinion 0.1.24):**
  - Markdown report: [`examples/live-run-output.md`](examples/live-run-output.md)
  - JSON telemetry: [`examples/live-run-telemetry.json`](examples/live-run-telemetry.json)
- **Demo Mode Replay (`--provider local-replay`, canned offline responses — no real model inference):**
  - Markdown report: [`examples/sample-run-output.md`](examples/sample-run-output.md)
  - JSON telemetry: [`examples/sample-run-telemetry.json`](examples/sample-run-telemetry.json)

---

## Building Blocks Tested

Every row below reflects direct empirical execution against `openminion==0.1.24` (PyPI wheel & source checkout `9204d66`) on Python 3.12.10 / Windows 11.

| OpenMinion 0.1 Building Block | How MinionTriage Used It | What Worked | What Did Not / Rough Edges |
| --- | --- | --- | --- |
| **Runtime & Config (`APIRuntime.from_config_path`)** | Shared application-owned runtime with isolated `home_root` / `data_root` and per-run `agents.json`. | Clean SQLite bootstrap (Alembic migrations + memory schema + policy store) in <1s; strict isolation from `~/.openminion`. | Omitting `"default_channel": "console"` inside a custom `agents.<id>` profile causes `GatewayService` to fail turns with `inbound authenticity denied (reason=invalid_channel, mode=warn)` even though `README.md`'s minimal `agents.json` snippet omits `default_channel`. |
| **Models & Providers (`openai`, `openrouter`, `cortensor`, `ollama`)** | Provider-neutral `agents.json` supporting `cortensor-portal`, `cortensor-router`, `gemini`, `openrouter`, `openai`, `ollama`, and offline Demo Mode (`local-replay`). | Validated live on Gemini (`gemini-3.5-flash-lite`) via OpenMinion 0.1.24; Cortensor Portal profile (`api.cortensor.app/v1`, `oss-20b`, 480s timeout) configured via `setup_catalog.py` preset but untested pending access (not penalized per Hackathon #5 rules). | `OpenAIProvider` raises `ProviderError(code="RATE_LIMITED")` immediately on `HTTP 429` with zero built-in retry/backoff, which trips free-tier 15-RPM limits across 4-stage `BrainRunner` runs (~22 LLM calls) unless the app adds stage-level cooldown retries. |
| **Tools (`@tool` + `forced_tools`)** | 3 `READ_ONLY` (`idempotent=True`) repo verification tools + 1 `WRITE_SAFE` (`write_test_stub`) tool; `forced_tools=["verify_file_reference"]`. | Run-scoped temporary registration & cleanup works cleanly across repeated turns; `forced_tools` reliably forces verification before answering. | **Bug (#3):** `execute_tool_spec_call()` dumps validated args via `parsed.model_dump(exclude_none=True)`, silently replacing explicit `None` arguments with non-`None` Python defaults! |
| **Permissions & ActionPolicy (`min_scope`, `approval_callback`)** | `READ_ONLY` tools run without prompts; `WRITE_SAFE` `Handoff` and `write_test_stub` pause for `approval_callback` (`allow_once` vs `deny`). | Default `READ_ONLY` auto-allow and `WRITE_SAFE` confirmation pause worked reliably; `deny` prevented disk writes with zero side effects. | `Handoff` does not forward the parent's `approval_callback` into `handoff.target.run()` (**Bug #4**), requiring a thin wrapper on the peer agent when both the handoff and target tool are `WRITE_SAFE`. |
| **Structured Output (`output_type=BaseModel`)** | Pydantic v2 models `TriageClassification` and `ReproPlan` passed to `Agent(output_type=...)` and `subagent(..., output_type=...)`. | Exact JSON validation and single wrapped-JSON extraction work cleanly; `AgentOutputValidationError` preserves `raw_text` and `validation_error`. | **Bug (#2):** `_extract_json_object()` only validates the *first* `{...}` dict in provider prose—if a model quotes an inline payload/config dict before the final JSON block, validation fails needlessly. |
| **Delegation (`subagent()` + `Handoff`)** | `subagent()` for bounded `ReproPlan` generation (isolated context + `timeout_seconds` + narrowed `tools`); `Handoff(target=stub_writer)` for policy-gated stub persistence. | `SubagentRunContext` isolation, `tool_allowlist`, and `Handoff` temporary profile registration/teardown work reliably. | **Bug (#1):** `subagent()` drops `parent.agent_id` (and has no `agent_id` kwarg), silently routing child turns to the default agent profile (breaking even `examples/sdk/delegation.py --agent ...`). **Bug (#4):** `Handoff` drops `cancel_event`, `timeout_seconds`, and `approval_callback`. Also note: a `Handoff` target registering its own `@tool`s must use a separate `APIRuntime` (`ToolRegistry.temporary_registration_scope()` raises a deadlock guard if shared). |
| **Streaming (`Agent.run_stream` + `APIRuntime.submit_turn`)** | Stage 1 uses `Agent.run_stream(on_delta=...)`; Stage 4 uses `APIRuntime.submit_turn()` iterating typed `TurnChunk` events and resolving `TurnResponse`. | `RuntimeTurnHandle.stream()` emits clean typed `TurnChunk` sequences and `TurnTelemetry` (`tokens_in`, `tokens_out`, `duration_ms`, `queue_wait_ms`). | `TurnResponse` exposes `session_id`/`run_id`/`run_state` only inside `response.metadata` (unlike `AgentRunResult`, which exposes them as top-level attributes)—minor API inconsistency between the two surfaces. |
| **Sessions & Threads** | Shared `session_id` across classification and executive summary; isolated `:handoff` / `:stub-writer` sessions; SQLite persistence verified. | Durable local SQLite session storage + clean `AgentRunResult.session_id` / `thread_id` / `run_id` propagation. | Works well for bounded local workflows. |
| **Diagnostics & Telemetry** | `runtime.runtime_posture()`, `runtime.tool_inventory_report()`, `AgentRunResult.stats/metadata`, and `TurnTelemetry` exported to JSON. | Built-in `runtime_posture()` and 106-tool inventory reporting are genuinely inspectable without black-box magic. | No major issues; telemetry structure is clean and easy to serialize. |

---

## What We Learned

1. **OpenMinion 0.1's local-first inspectability is a real differentiator.** Unlike opaque agent frameworks, being able to bootstrap a self-contained SQLite runtime per project (`home_root`/`data_root`), inspect `runtime_posture()`, enforce `READ_ONLY` vs. `WRITE_SAFE` risk classes via `ActionPolicy`, and stream typed `TurnChunk` events through one unified `APIRuntime` made building a deterministic, auditable engineering workflow genuinely pleasant.
2. **Multi-profile provider switching is almost effortless—except where `subagent()` drops `agent_id` ([Issue #949](https://github.com/openminion/openminion/issues/949) / [PR #972](https://github.com/openminion/openminion/pull/972)).** OpenMinion's `setup_catalog.py` already includes `cortensor-portal`, `cortensor-router`, `gemini`, `openrouter`, `openai`, and `ollama`. However, because `subagent(parent, ...)` in `0.1.24` does not pass `parent.agent_id` directly (**Finding #1**, filed as [`openminion/openminion#949`](https://github.com/openminion/openminion/issues/949) and addressed in [`PR #972`](https://github.com/openminion/openminion/pull/972) — `Refs #949`), any application running on a non-default profile (such as `triage-gemini` or `triage-cortensor-portal`) silently falls back to the default profile inside child subagents unless the caller manually patches `child.agent_id = parent.agent_id`.
3. **Live `BrainRunner` `terminal_parent` finalizer summarizes in prose unless the JSON schema contract is in the user turn prompt (plus multi-object JSON scanning).** In `0.1.24`, `Agent._build_payload()` (`src/openminion/api/agent.py:158-194`) does not inject `output_type.model_json_schema()` into the runtime turn payload (validation runs post-turn in `Agent._coerce_output()`). **Repro:** (1) configure `Agent(tools=[...], forced_tools=["verify_file_reference"], output_type=TriageClassification)` with the JSON schema only in `instructions` (`override_system_prompt`); (2) run `agent.run_stream(...)` live on `--provider gemini` (`gemini-3.5-flash-lite`); (3) after tool calls complete, `BrainRunner`'s `terminal_parent` pass emits bulleted English prose instead of JSON, raising `AgentOutputValidationError: Invalid JSON: expected ident at line 1 column 3`; (4) injecting the RFC 8259 JSON schema contract directly into the user `message` (`_classification_prompt()` / `_repro_prompt()` in `src/minion_triage/workflow.py`) fixes live runs deterministically. Furthermore, scanning all top-level decodable JSON objects instead of stopping at the first `{...}` (**Finding #2**) eliminates avoidable `AgentOutputValidationError` failures when models quote inline dicts in prose.
4. **Tool argument validation should preserve explicit `None`.** Dumping validated Pydantic tool args with `exclude_none=True` (**Finding #3**) makes it impossible for a tool with a nullable parameter and a non-`None` default (e.g. `max_results: int | None = 10`) to ever receive `None`. Preserving keys present in `model_fields_set` fixes this cleanly.
5. **Peer `Handoff` should inherit parent turn controls.** Because `build_delegate_tool()` calls `handoff.target.run(message)` with no kwargs (**Finding #4**), parent turn deadlines, cancellation events, and `approval_callback` hooks stop at the handoff boundary. Propagating active controls via a `ContextVar` brings `Handoff` into alignment with `API_COMPATIBILITY.md`'s nested-cancellation contract.
6. **Minimal `agents.json` profiles should default `default_channel` to `"console"` (or document it).** Hand-writing an `agents.json` profile following `README.md`'s snippet without `"default_channel": "console"` fails at `GatewayService` with `inbound authenticity denied (reason=invalid_channel, mode=warn)`. Defaulting blank `default_channel` to `"console"` in `AgentProfileConfig` or `GatewayService` would save new SDK builders immediate friction.

> **Standalone Rubric Docs & Upstream Audit:** See [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md), [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md), and [`UPSTREAM-SDK-FINDINGS.md`](UPSTREAM-SDK-FINDINGS.md) for minimal repros, exact file/line citations, and patch diffs verified by [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py).

---

## Project Structure

```text
cortensor-minion/
├── config/agents.example.json          # Multi-provider OpenMinion 0.1 profiles (Cortensor Portal/Router, Gemini, OpenRouter, OpenAI, Ollama)
├── examples/
│   ├── live-run-output.md              # Real live Gemini end-to-end Markdown triage report (OpenMinion 0.1.24)
│   ├── live-run-telemetry.json         # Real live Gemini OpenMinion 0.1.24 JSON execution telemetry
│   ├── sample-run-output.md            # Demo Mode Replay Markdown report (canned local-replay, no real model inference)
│   └── sample-run-telemetry.json       # Demo Mode Replay OpenMinion 0.1.24 JSON telemetry (local-replay)
├── fixtures/
│   ├── sample-repo/                    # Realistic Python + TypeScript target repo with real defects
│   └── issues/                         # 3 real-world bug report JSON fixtures (Python, TypeScript/Vitest, Security P0)
├── src/minion_triage/
│   ├── cli.py                          # Typer CLI (run, doctor, list-fixtures)
│   ├── github_ingest.py                # Live GitHub REST API issue ingester + local JSON loader
│   ├── models.py                       # Pydantic v2 contracts (TriageClassification, ReproPlan, TelemetryEnvelope)
│   ├── renderer.py                     # Markdown report + Rich terminal panels + JSON export
│   ├── replay_server.py                # In-process OpenAI-compatible HTTP server for deterministic offline OpenMinion runs
│   ├── repo_tools.py                   # Workspace-confined OpenMinion @tool definitions (READ_ONLY + WRITE_SAFE)
│   ├── runtime_config.py               # Isolated OpenMinion agents.json generator
│   └── workflow.py                     # Core 4-stage MinionTriageWorkflow orchestrator
├── tests/
│   ├── test_ingest_and_tools.py        # Unit tests for ingestion, path confinement, and @tool risk scopes
│   ├── test_workflow_e2e.py            # Full E2E tests through real OpenMinion 0.1.24 runtime
│   └── test_upstream_sdk_findings.py   # Minimal pytest proofs reproducing all 4 upstream OpenMinion 0.1.24 bugs
├── RUN-DEMO.bat                        # 1-click Windows terminal demo runner for OBS recording
├── SUBMISSION-GUIDE.md                 # Free API key guide, 2-min OBS voiceover script, and Hackathon #5 PR steps
├── SUBMISSION_COPY.md                  # Ready-to-paste DoraHacks BUIDL text & Hackathon #5 submission PR description
├── UPSTREAM-SDK-FINDINGS.md            # Bonus upstream OpenMinion 0.1.24 bug reports + unified patch diffs
├── STATUS.md                           # Project status & roadmap
└── RELEASE.md                          # Version changelog
```

---

## License

MIT — see [`LICENSE`](LICENSE). OpenMinion itself is Apache-2.0 and has no token or investment offering.
