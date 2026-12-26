# cortensor-bridge

[![CI](https://github.com/Terrakin99/cortensor-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/Terrakin99/cortensor-bridge/actions/workflows/ci.yml)

`cortensor-bridge` is a reusable OpenMinion `0.1.27` local manifest plugin and streamed cutover workbench for Cortensor Mainnet Alpha. It helps builders move an OpenMinion agent configuration from local or hosted OpenAI-compatible testing to Cortensor Portal (`/v1`) or Cortensor Router (`/api/v2/completions`) with endpoint checks, PoI consistency probes, posture audits, and approval-gated config generation.

Built for Cortensor Hackathon #5 (MIT License).

## What It Includes

1. **Reusable OpenMinion Local Manifest Plugin (`plugins/cortensor_bridge/`)**
   - Loaded via `OPENMINION_PLUGIN_PATHS` using the `openminion.tools` authoring contract (`Plugin`, `ToolDecl`, `ToolDependencyDecl`, `ToolFamilySpec`, `build_registrar`).
   - `plugin.cortensor_bridge.probe_endpoint` (`READ_ONLY`, idempotent, `httpx` dependency probe): checks `/v1/models`, `/v1/chat/completions`, or `/api/v2/completions` (with `max_tokens=256` to clear reasoning prefixes) and flags `/api/v1` rewrite quirks, `text/event-stream` responses on non-streaming calls, `urn:blob` pending envelopes, benign top-level `"message"` strings, nested gateway `data.choices` envelopes, and reasoning-budget truncation (`finish_reason="length"` with empty `content`).
   - `plugin.cortensor_bridge.check_tool_fidelity` (`READ_ONLY`, idempotent): runs 1 to 5 structured JSON consistency checks, strips `<thought>...</thought>` reasoning blocks before parsing, and reports `valid_json_rate`, `exact_answer_rate`, `poi_agreement_ratio`, and p50/max latency.
   - `plugin.cortensor_bridge.audit_posture` (`READ_ONLY`, idempotent): checks an OpenMinion `agents.json` for plaintext `api_key` values, low `timeout_seconds` (<90s) on Cortensor or Gemma profiles, missing `session_id`/`session_ids`, and plugin enablement.
   - `plugin.cortensor_bridge.write_cutover_profile` (`WRITE_SAFE`, `dangerous=True`): writes `agents.cortensor.json`, `.env.cortensor.example`, and a SHA-256 `cutover_receipt.json`, creates timestamped backups before overwriting, and rejects secret-like inputs (`ctp_`, `gsk_`, `sk-`, `AIza`, `AQ.`, `github_pat_`, `ghp_`).

2. **Streamed `APIRuntime.submit_turn()` Workbench & SQLite Ledger (`src/cortensor_bridge/`)**
   - `workbench.py`: uses `APIRuntime.submit_turn()` and `RuntimeTurnHandle.stream()` to stream `status`, `approval`, and `final_text` chunks, resolve approvals (`allow_once` or `deny`) via `handle.resolve_approval()`, and cancel mid-approval via `handle.cancel()`.
   - `ledger.py`: stores application-owned `cutover_requests` rows (`request_id`, `session_id`, `trace_id`, `result_id`, `idempotency_key`, `status`, `approval_decision`, `chunk_count`) in SQLite.
   - `Handoff`, `subagent()`, and `MemoryBundle`: wires a Cutover Coordinator `Agent` to a read-only Diagnostics Specialist `subagent()` and exports a portable `MemoryBundle` JSON snapshot.

3. **Zero-Key Cortensor Router & Portal Fault Simulator (`simulator.py`)**
   - Local HTTP server reproducing `healthy_portal`, `urn_pending_recovery`, `benign_message_envelope`, `session_failover`, `sse_non_streaming`, and `approval_tool_call` with zero API keys.

4. **Validated Operational Runbook (`skills/cortensor-cutover-runbook/SKILL.md`)**
   - Checked against OpenMinion's own `parse_markdown()` and `build_recipe()` with zero warnings.

## Quickstart (Windows PowerShell / Linux / macOS)

Requires Python 3.11+ (verified on Python 3.15.2 on Windows).

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
```

Run the zero-key fault simulator and unit test suite:

```powershell
cortensor-bridge doctor --json
cortensor-bridge simulate --json
pytest -v
```

Run against live Cortensor Portal (`https://api.cortensor.app/v1`, no secrets stored in repo):

```powershell
$env:CORTENSOR_PORTAL_API_KEY = "your-cortensor-portal-key"
cortensor-bridge probe https://api.cortensor.app/v1 --model oss-20b --api-key-env CORTENSOR_PORTAL_API_KEY --fidelity --json
python examples/run_live_verification.py --portal-only
```

## Live Real-Model Verification Summary

Recorded in `examples/live_runs/live_verification_report.json` (Cortensor Portal re-verified on `openminion==0.1.27` on `2026-12-15`, Python 3.15.2, Windows; Gemini, Gemma 4, and Groq rows retained from the earlier multi-provider run):

| Provider / Model | Check | Outcome | Observed Numbers |
|---|---|---|---|
| Cortensor Portal (`api.cortensor.app/v1`) | `GET /v1/models` | Pass | HTTP 200 (`799-940ms`), lists `gemma4`, `oss-120b`, `oss-20b`, `qwen` |
| Cortensor Portal (`oss-20b`) | `probe_endpoint` + `check_tool_fidelity` (3 runs) | Pass | `probe_endpoint` HTTP 200 (`27.6s`, 0 findings); `100%` valid JSON, `100%` exact sum, `100%` PoI agreement, `21.5s` p50 (`23.0s` max) |
| Cortensor Portal (`oss-20b`) | `/v1/completions` & `/v1/messages` | Pass (with quirk) | `/v1/completions` `16.1s` (nested `data.choices` envelope); `/v1/messages` `22.3s` |
| Cortensor Portal (`oss-20b`) | `CortensorProvider(api_mode="openai_chat")` | Pass | `17.8s`, `97` total tokens (`api_key` passed directly) |
| Cortensor Portal (`gemma4`) | `check_tool_fidelity` (3 runs) | Pass | `100%` valid JSON, `100%` exact sum, `100%` PoI agreement, `21.1s` p50 (`26.6s` max) |
| Cortensor Portal (`qwen`) | `check_tool_fidelity` (2 runs) | Fail | `run_1` and `run_2` both timed out at `45s` |
| Cortensor Portal (`oss-20b`) | `openminion doctor` + `submit_turn` (`0.1.27`) | Partial / Fail | Static doctor `22 ok, 4 warn, 0 fail`; `doctor --check-turn` timed out at `90s`; `submit_turn` audit/deny/allow turns all hit `turn_timeout` at `180s` |
| Gemini `gemini-3.1-flash-lite-preview` | `openminion doctor --check-turn --json` | Pass | `23` ok, `4` warn, `0` fail |
| Gemini `gemini-3.1-flash-lite-preview` | `submit_turn` read-only `audit_posture` | Pass | `8.3s`, `1` tool call, `28` chunks |
| Gemini `gemini-3.1-flash-lite-preview` | `submit_turn` streamed `deny` | Pass | `5.0s`, `1` approval chunk, `0` files written |
| Gemini `gemini-3.1-flash-lite-preview` | `submit_turn` streamed `allow_once` | Pass | `12.7s`, `1` tool call, SHA-256 receipt written |
| Gemini `gemini-3.1-flash-lite-preview` | Cross-turn session recall | Partial | Recalled audit verdict, leaked `respond(...)` text |
| Gemma 4 `gemma-4-26b-a4b-it` (Google AI Studio) | `check_tool_fidelity` (3 runs) | Mixed | Run 2 emitted `<thought>` + valid JSON; runs 1 & 3 hit Google HTTP 503 |
| Gemma 4 `gemma-4-26b-a4b-it` (Google AI Studio) | `submit_turn` `audit_posture` | Partial | `23.5s`, `1` tool call ran (`tool_errors=0`); closure judge failed closed |
| Groq `qwen/qwen3.8-27b` | `check_tool_fidelity` (3 runs) | Pass | `100%` valid JSON, `100%` PoI agreement, `181ms` p50 |

## Upstream OpenMinion Issues Filed

Every bug below was reproduced identically on PyPI `openminion==0.1.25`, `dev` (`e2689d8`), and re-verified on PyPI `openminion==0.1.27` (`2026-12-15`) with scripts in `repros/`. All four issues were independently reproduced and confirmed by `@wireindevice` on `dev` (`e2689d8e`, `#1012` flagged high-priority). Fix PRs `#1013`, `#1014`, and `#1015` remain parked in Draft while the OpenMinion core hold is active.

- [#1009](https://github.com/openminion/openminion/issues/1009): `api: APIRuntime.submit_turn() rejects omitted session_id and drops target` (Draft PR [#1013](https://github.com/openminion/openminion/pull/1013))
- [#1010](https://github.com/openminion/openminion/issues/1010): `llm(cortensor): CortensorProvider fails on top-level "message" with valid choices and overrides explicit max_output_tokens below 4096` (Draft PR [#1014](https://github.com/openminion/openminion/pull/1014))
- [#1011](https://github.com/openminion/openminion/issues/1011): `plugins: _build_default_plugin_registry() ignores APIRuntime home_root when OPENMINION_PLUGIN_PATHS is unset` (Draft PR [#1015](https://github.com/openminion/openminion/pull/1015))
- [#1012](https://github.com/openminion/openminion/issues/1012): `api: APIRuntime.submit_turn(deliver=False) silently replays Turn 1 on subsequent turns for the same session_id`

## Demo Video & Links

- GitHub repository: https://github.com/Terrakin99/cortensor-bridge
- Release `v0.2.0` direct demo download: https://github.com/Terrakin99/cortensor-bridge/releases/download/v0.2.0/cortensor_bridge_demo.mp4
- Recorded 1080p walkthrough (`demo/cortensor_bridge_demo.mp4`) captured directly from live runs (`demo/demo_transcript.json`) via `demo/capture_demo_transcript.py` and `demo/render_demo_video.py`.

Additional documented findings and reproduction scripts live in `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, and `repros/`.

## Documentation Index

- `BUILDING_BLOCKS_TESTED.md`: Component-by-component OpenMinion 0.1.27 and model test matrix
- `WHAT_WE_LEARNED.md`: Actionable SDK, Portal, and provider feedback
- `STATUS.md`: Current project status and verification state
- `RELEASE.md`: Release changelog (`v0.3.0`, `v0.2.0`, `v0.1.0`)
