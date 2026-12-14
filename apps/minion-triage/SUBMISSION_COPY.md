# Cortensor Hackathon #5 — Ready-to-Paste Submission Copy

> Replace `<INSERT_DEMO_VIDEO_URL>` (and `<INSERT_SUBMISSION_PR_URL>` on DoraHacks) after uploading your 1–5 minute live-model OBS terminal recording.

---

## (a) Ready-to-Paste DoraHacks BUIDL Description

**Project Title:** MinionTriage — Deterministic GitHub Issue Triage, File Verification & Minimal Test-Stub Agent on OpenMinion 0.1

**One-Line Summary:**  
Repeatable 4-stage engineering triage agent built natively on the OpenMinion `0.1.24` Python SDK that verifies referenced repository files via `READ_ONLY` tools, synthesizes bounded reproduction plans via `subagent()`, gates `pytest`/`vitest` test-stub disk writes behind `ActionPolicy` + `Handoff`, and streams typed `TurnChunk` telemetry.

### Links
- **Public GitHub Repository:** https://github.com/nadir-belarbi/cortensor-minion
- **Live Model Demo Video (1–5 min):** https://youtu.be/J4duOZeUgxs
- **Hackathon #5 Submission PR:** `<INSERT_SUBMISSION_PR_URL>`
- **Saved Real Live Gemini Run Artifacts:**
  - Markdown Triage Report: [`examples/live-run-output.md`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/examples/live-run-output.md)
  - OpenMinion 0.1.24 JSON Telemetry: [`examples/live-run-telemetry.json`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/examples/live-run-telemetry.json)
- **Upstream OpenMinion Contributions:**
  - Bug Report (Issue #949): https://github.com/openminion/openminion/issues/949
  - Proposed Fix (PR #972): https://github.com/openminion/openminion/pull/972
  - Full 4-Finding SDK Audit & Repro Tests: [`UPSTREAM-SDK-FINDINGS.md`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/UPSTREAM-SDK-FINDINGS.md) & [`tests/test_upstream_sdk_findings.py`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/tests/test_upstream_sdk_findings.py)

### Problem
Engineering teams lose hours triaging bug reports that cite stale or deleted file paths, omit deterministic reproduction checklists, or lack a runnable failing test stub. Generic chat wrappers hallucinate paths and mix read/write actions without auditable policy boundaries.

### How MinionTriage Uses the OpenMinion `0.1.24` Python SDK
All LLM inference, tool dispatch, permission enforcement, delegation, and session persistence run directly through OpenMinion `0.1.24` (zero direct LLM HTTP wrappers):

1. **Isolated `APIRuntime` & Diagnostics:** Bootstraps an application-owned `APIRuntime.from_config_path(...)` with isolated `home_root` / `data_root` SQLite storage (never polluting `~/.openminion`) and records `runtime.runtime_posture()` + `runtime.tool_inventory_report()`.
2. **Stage 1 — `Agent.run_stream()` + `READ_ONLY` `@tool` + `forced_tools` + Pydantic `output_type`:** Runs `triage_classifier` with three workspace-confined `@tool(min_scope="READ_ONLY", idempotent=True)` tools (`inspect_repo_tree`, `verify_file_reference`, `read_code_excerpt`), `forced_tools=["verify_file_reference"]`, and `output_type=TriageClassification` to confirm existing files/symbols and flag stale or missing paths.
3. **Stage 2 — Bounded `subagent()` Delegation:** Spawns an isolated `subagent()` (`repro_planner`) with narrowed tool access (`[read_code_excerpt]`), explicit `timeout_seconds`, and `output_type=ReproPlan` to generate a deterministic reproduction checklist and minimal `pytest` (Python) or `vitest` (TypeScript/JS) stub.
4. **Stage 3 — Policy-Gated `Handoff` + `WRITE_SAFE` `@tool` + `approval_callback`:** Routes file persistence through `Handoff(target=stub_writer)` and a `WRITE_SAFE` `write_test_stub` tool. In default dry-run mode, `approval_callback` denies writes and OpenMinion's `ActionPolicy` blocks disk mutation; passing `--approve-write` grants `allow_once` and records a full approval audit trail.
5. **Stage 4 — Typed Iterator Streaming (`APIRuntime.submit_turn()`):** Reuses the shared SQLite `session_id` to stream typed `TurnChunk` events via `RuntimeTurnHandle.stream()`, resolves `TurnResponse` + `TurnTelemetry`, and exports Markdown + JSON execution telemetry.

### Honest Provider Validation Status
- **Validated live on Gemini via OpenMinion 0.1.24; Cortensor Portal profile configured but untested pending access (not penalized per Hackathon #5 rules).**
- Live Gemini (`gemini-3.5-flash-lite`) run recorded 90,392 total input tokens and 3,661 output tokens across 22 OpenMinion `BrainRunner` LLM calls and 5 tool calls (`examples/live-run-telemetry.json`).
- Offline CI / Zero-Key verification (`--provider local-replay`) is explicitly bannered `DEMO MODE: local-replay canned responses (no real model inference)` in both CLI output and rendered Markdown reports.

### Building Blocks Tested (Summary)
- **Runtime & Config (`APIRuntime.from_config_path`):** Isolated per-project SQLite `home_root`/`data_root` + `runtime_posture()` + `tool_inventory_report()`.
- **Models & Providers:** Provider-neutral `agents.json` validated live on Gemini (`gemini-3.5-flash-lite`); Cortensor Portal preset configured; stage-level `HTTP 429` retry handling added for rate-limited endpoints.
- **Tools (`@tool` + `forced_tools`):** 3 `READ_ONLY` repo verification tools (`forced_tools=["verify_file_reference"]`) + 1 `WRITE_SAFE` `write_test_stub` tool.
- **Permissions & ActionPolicy:** `READ_ONLY` auto-allows; `WRITE_SAFE` pauses for `approval_callback` (`deny` in dry-run, `allow_once` with `--approve-write`).
- **Structured Output (`output_type=BaseModel`), Delegation (`subagent()` + `Handoff`), Streaming & Sessions:** Pydantic v2 `TriageClassification` + `ReproPlan`, bounded `subagent()`, policy-gated `Handoff`, and typed `TurnChunk` streaming on a shared SQLite `session_id`.

### What We Learned
1. **Local-first inspectability is OpenMinion 0.1's strongest differentiator:** Isolated SQLite `home_root`/`data_root`, `runtime_posture()`, declarative `READ_ONLY` vs. `WRITE_SAFE` `ActionPolicy` gates, and typed `TurnChunk` streaming make auditable developer tools clean to build.
2. **Live `BrainRunner` `terminal_parent` finalizer repro:** In `0.1.24`, `Agent._build_payload()` does not forward `output_type.model_json_schema()` to `BrainRunner`. During live Gemini (`gemini-3.5-flash-lite`) runs with `forced_tools=["verify_file_reference"]` and the JSON schema only in `instructions`, `terminal_parent` summarized tool output in prose and raised `AgentOutputValidationError: Invalid JSON: expected ident at line 1 column 3`. Injecting the RFC 8259 schema contract into the user `message` fixes live runs deterministically.
3. **`subagent()` drops `parent.agent_id` ([Issue #949](https://github.com/openminion/openminion/issues/949) / [PR #972](https://github.com/openminion/openminion/pull/972)):** Non-default profiles (`triage-gemini`, `triage-cortensor-portal`) silently fall back to `default_agent` inside child subagents unless patched.
4. **Tool arg validation, `Handoff` controls & `default_channel`:** `execute_tool_spec_call()` uses `exclude_none=True` (clobbering explicit `None`), `Handoff` drops parent `cancel_event`/`timeout_seconds`/`approval_callback`, and minimal `agents.json` profiles need `"default_channel": "console"`.

### Bug Reports & Fix PRs Bonus
While building and testing MinionTriage against `openminion==0.1.24`, we isolated 4 reproducible SDK bugs (each locked down by a deterministic `pytest` proof in `tests/test_upstream_sdk_findings.py` with unified patch diffs in `UPSTREAM-SDK-FINDINGS.md`):
1. **`subagent()` drops `parent.agent_id`** (`src/openminion/api/handoff.py:250-321`), silently misrouting child turns on non-default profiles (`triage-gemini`, `triage-cortensor-portal`) to the default agent — filed upstream as [`openminion/openminion#949`](https://github.com/openminion/openminion/issues/949) and fixed in [`openminion/openminion#972`](https://github.com/openminion/openminion/pull/972).
2. **`Agent._coerce_output()` / `_extract_json_object()`** stops at the *first* `{...}` dict in prose instead of scanning decodable JSON objects, causing false `AgentOutputValidationError` failures when models quote inline dicts. Additionally, `Agent._build_payload()` does not propagate `output_type` schema hints into `BrainRunner`'s `terminal_parent` finalizer.
3. **`execute_tool_spec_call()`** dumps validated Pydantic tool args with `exclude_none=True`, silently reverting explicit `None` arguments back to non-`None` Python defaults.
4. **`Handoff` / `build_delegate_tool()`** calls `handoff.target.run(message)` without propagating parent `cancel_event`, remaining `timeout_seconds`, or `approval_callback`.

### Setup & One-Command Verification
```powershell
git clone https://github.com/nadir-belarbi/cortensor-minion.git
cd cortensor-minion
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
.\.venv\Scripts\python.exe -m pytest -v
# -> 19 passed
copy .env.example .env  # set GEMINI_API_KEY (or CORTENSOR_API_KEY)
.\RUN-DEMO.bat          # runs doctor + live --provider gemini --approve-write
```

---

## (b) Ready-to-Paste PR Description (`https://github.com/cortensor/community-projects` — Cortensor Hackathon #5 Submission)

**Target Repository:** `https://github.com/cortensor/community-projects` (fork & open PR)  
**PR Title:** `Hackathon #5 Submission: MinionTriage (OpenMinion 0.1.24 Issue Triage & Policy-Gated Test-Stub Agent)`

### Project Overview
- **Project Name:** MinionTriage
- **Public Repository:** https://github.com/nadir-belarbi/cortensor-minion
- **Demo Video (1–5 min, real model run):** https://youtu.be/J4duOZeUgxs
- **OpenMinion Version Pinned & Tested:** `openminion==0.1.24` (Python 3.12 / Windows 11)
- **License:** MIT ([`LICENSE`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/LICENSE))
- **Provider Validation Status:** Validated live on Gemini via OpenMinion 0.1.24 ([`examples/live-run-output.md`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/examples/live-run-output.md), [`examples/live-run-telemetry.json`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/examples/live-run-telemetry.json)); Cortensor Portal profile configured (`https://api.cortensor.app/v1`, `oss-20b`, 480s timeout) but untested pending access (not penalized per Hackathon #5 rules). Offline replay artifacts (`examples/sample-run-*`) are explicitly labeled **Demo Mode Replay**.

### Setup & Run Instructions
```powershell
git clone https://github.com/nadir-belarbi/cortensor-minion.git
cd cortensor-minion
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
.\.venv\Scripts\python.exe -m pytest -v
copy .env.example .env  # set GEMINI_API_KEY or CORTENSOR_API_KEY
.\RUN-DEMO.bat          # runs doctor + live --provider gemini --approve-write
```

### OpenMinion 0.1 Workflow Summary
MinionTriage ingests a live GitHub issue URL or local bug JSON and executes a 4-stage pipeline on an isolated `APIRuntime`:
1. **Stage 1 (`Agent.run_stream` + `READ_ONLY` `@tool` + `forced_tools`):** Verifies candidate repository files and symbols (`inspect_repo_tree`, `verify_file_reference`, `read_code_excerpt`) and validates structured Pydantic output (`TriageClassification`).
2. **Stage 2 (`subagent()`):** Delegates reproduction planning to an isolated, timeout-bounded `subagent()` returning a typed `ReproPlan` (`pytest` or `vitest` stub).
3. **Stage 3 (`Handoff` + `WRITE_SAFE` `@tool` + `approval_callback`):** Gates disk writes through OpenMinion's `ActionPolicy` (`deny` in default dry-run mode; `allow_once` with `--approve-write`).
4. **Stage 4 (`APIRuntime.submit_turn()`):** Streams typed `TurnChunk` events on the shared SQLite `session_id` and exports Markdown + JSON telemetry.

---

### Building Blocks Tested

| OpenMinion 0.1 Building Block | How MinionTriage Used It | What Worked | What Did Not / Rough Edges |
| --- | --- | --- | --- |
| **Runtime & Config (`APIRuntime.from_config_path`)** | Shared application-owned runtime with isolated `home_root` / `data_root` and per-run `agents.json`. | Clean SQLite bootstrap (Alembic migrations + memory schema + policy store) in <1s; strict isolation from `~/.openminion`. | Omitting `"default_channel": "console"` inside a custom `agents.<id>` profile causes `GatewayService` to fail turns with `inbound authenticity denied (reason=invalid_channel, mode=warn)` even though `README.md`'s minimal `agents.json` snippet omits `default_channel`. |
| **Models & Providers (`openai`, `openrouter`, `cortensor`, `ollama`)** | Provider-neutral `agents.json` supporting `cortensor-portal`, `cortensor-router`, `gemini`, `openrouter`, `openai`, `ollama`, and offline Demo Mode (`local-replay`). | Validated live on Gemini (`gemini-3.5-flash-lite`) via OpenMinion 0.1.24; Cortensor Portal profile (`api.cortensor.app/v1`, `oss-20b`, 480s timeout) configured via `setup_catalog.py` preset (untested pending access). | `OpenAIProvider` raises `ProviderError(code="RATE_LIMITED")` immediately on `HTTP 429` with zero built-in retry/backoff, which trips free-tier 15-RPM limits across 4-stage `BrainRunner` runs (~22 LLM calls) unless the application adds stage-level cooldown retries. |
| **Tools (`@tool` + `forced_tools`)** | 3 `READ_ONLY` (`idempotent=True`) repo verification tools + 1 `WRITE_SAFE` (`write_test_stub`) tool; `forced_tools=["verify_file_reference"]`. | Run-scoped temporary registration & cleanup works cleanly across repeated turns; `forced_tools` reliably forces verification before answering. | **Bug (#3):** `execute_tool_spec_call()` dumps validated args via `parsed.model_dump(exclude_none=True)`, silently replacing explicit `None` arguments with non-`None` Python defaults. |
| **Permissions & ActionPolicy (`min_scope`, `approval_callback`)** | `READ_ONLY` tools run without prompts; `WRITE_SAFE` `Handoff` and `write_test_stub` pause for `approval_callback` (`allow_once` vs `deny`). | Default `READ_ONLY` auto-allow and `WRITE_SAFE` confirmation pause worked reliably; `deny` prevented disk writes with zero side effects. | `Handoff` does not forward the parent's `approval_callback` into `handoff.target.run()` (**Bug #4**), requiring a thin wrapper on the peer agent when both the handoff and target tool are `WRITE_SAFE`. |
| **Structured Output (`output_type=BaseModel`)** | Pydantic v2 models `TriageClassification` and `ReproPlan` passed to `Agent(output_type=...)` and `subagent(..., output_type=...)`. | Exact JSON validation and single wrapped-JSON extraction work cleanly; `AgentOutputValidationError` preserves `raw_text` and `validation_error`. | `Agent._build_payload()` does not pass `output_type` JSON schema hints into `BrainRunner`'s `terminal_parent` finalizer, so multi-tool turns summarize in prose unless the user `message` explicitly demands the JSON schema. **Bug (#2):** `_extract_json_object()` only validates the *first* `{...}` dict in provider prose. |
| **Delegation (`subagent()` + `Handoff`)** | `subagent()` for bounded `ReproPlan` generation (isolated context + `timeout_seconds` + narrowed `tools`); `Handoff(target=stub_writer)` for policy-gated stub persistence. | `SubagentRunContext` isolation, `tool_allowlist`, and `Handoff` temporary profile registration/teardown work reliably. | **Bug (#1 — [Issue #949](https://github.com/openminion/openminion/issues/949) / [PR #972](https://github.com/openminion/openminion/pull/972)):** `subagent()` drops `parent.agent_id`, silently routing child turns to the default agent profile. **Bug (#4):** `Handoff` drops `cancel_event`, `timeout_seconds`, and `approval_callback`. Also, a `Handoff` target registering its own `@tool`s must use a separate `APIRuntime` to avoid `ToolRegistry.temporary_registration_scope()` deadlock guard. |
| **Streaming (`Agent.run_stream` + `APIRuntime.submit_turn`)** | Stage 1 uses `Agent.run_stream(on_delta=...)`; Stage 4 uses `APIRuntime.submit_turn()` iterating typed `TurnChunk` events and resolving `TurnResponse`. | `RuntimeTurnHandle.stream()` emits clean typed `TurnChunk` sequences and `TurnTelemetry`. | `TurnResponse` exposes `session_id`/`run_id`/`run_state` only inside `response.metadata` (unlike `AgentRunResult`, which exposes them as top-level attributes). |
| **Sessions, Threads & Diagnostics** | Shared `session_id` across classification and executive summary; isolated `:handoff` / `:stub-writer` sessions; `runtime_posture()` + `tool_inventory_report()`. | Durable local SQLite session storage and inspectable `runtime_posture()` + 106-tool inventory reporting. | Clean and easy to serialize. |

---

### What We Learned

1. **Local-first inspectability is OpenMinion 0.1's strongest differentiator:** Per-project isolated SQLite `home_root`/`data_root`, `runtime_posture()`, declarative `READ_ONLY` vs. `WRITE_SAFE` `ActionPolicy` gates, and typed `TurnChunk` streaming made an auditable developer tool genuinely clean to build.
2. **`subagent()` should inherit `parent.agent_id` ([Issue #949](https://github.com/openminion/openminion/issues/949) / [PR #972](https://github.com/openminion/openminion/pull/972)):** `subagent(parent, ...)` in `0.1.24` omits `agent_id` when constructing the child `Agent`, causing non-default profiles (`triage-gemini`, `triage-cortensor-portal`) to silently fall back to `default_agent` inside subagents. Filed upstream in `#949` and fixed in `PR #972`.
3. **Structured output (`output_type=BaseModel`) needs `BrainRunner` finalization awareness and multi-object JSON scanning (live repro):** In `0.1.24`, `Agent._build_payload()` does not pass `output_type.model_json_schema()` to `BrainRunner`. **Repro:** configure `Agent(tools=[...], forced_tools=["verify_file_reference"], output_type=TriageClassification)` with the schema only in `instructions`, then run live on `--provider gemini` (`gemini-3.5-flash-lite`)—`BrainRunner`'s `terminal_parent` finalizer summarizes tool results in English prose and raises `AgentOutputValidationError: Invalid JSON: expected ident at line 1 column 3`. Injecting the RFC 8259 schema contract directly into the user `message` fixes live runs deterministically, and `_extract_json_object()` should scan all decodable `{...}` spans rather than failing on an earlier inline dict in prose.
4. **Tool argument validation should preserve explicit `None`:** `_validated_tool_arguments()` uses `model_dump(exclude_none=True)`, silently clobbering explicit `None` arguments back to non-`None` Python defaults. Preserving `parsed.model_fields_set` fixes this cleanly.
5. **Peer `Handoff` should propagate active turn controls & HTTP 429 retries help multi-stage `BrainRunner` apps:** Propagating `cancel_event`, `timeout_seconds`, and `approval_callback` across `build_delegate_tool()`, plus adding optional `HTTP 429` exponential backoff in `OpenAIProvider`, significantly improves multi-stage reliability on rate-limited endpoints.
6. **Default `default_channel` to `"console"` in minimal `agents.json` profiles:** Prevents `GatewayService` `invalid_channel` errors when following the minimal config example.

### Bug Reports & Fix PRs Bonus
- **Upstream Issue:** [`openminion/openminion#949`](https://github.com/openminion/openminion/issues/949) — `subagent()` drops `parent.agent_id`, silently routing child turns on non-default profiles (`triage-gemini`, `triage-cortensor-portal`) to `default_agent`.
- **Upstream Fix PR:** [`openminion/openminion#972`](https://github.com/openminion/openminion/pull/972) (`Refs #949`) — passes `agent_id=parent.agent_id` in `subagent()`.
- **Full 4-Finding SDK Audit & Repro Tests:** [`UPSTREAM-SDK-FINDINGS.md`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/UPSTREAM-SDK-FINDINGS.md) and [`tests/test_upstream_sdk_findings.py`](https://github.com/nadir-belarbi/cortensor-minion/blob/main/tests/test_upstream_sdk_findings.py).

### Submission Checklist
- [x] Built directly on OpenMinion `0.1.24` Python SDK (`openminion==0.1.24` pinned)
- [x] Real live model run artifacts included (`examples/live-run-output.md`, `examples/live-run-telemetry.json`)
- [x] Offline replay mode explicitly bannered as `DEMO MODE` (never presented as live inference)
- [x] `## Building Blocks Tested` and `## What We Learned` documented in `README.md` and standalone rubric files
- [x] 19 `pytest` tests passing (`python -m pytest` exit code `0`)
- [x] Verified upstream issue ([#949](https://github.com/openminion/openminion/issues/949)) and fix PR ([#972](https://github.com/openminion/openminion/pull/972)) linked
- [x] MIT `LICENSE`, `.env.example`, and zero secrets in git working tree or history
