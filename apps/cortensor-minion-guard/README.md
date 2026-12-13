# Cortensor Minion Guard

Autonomous repository, secret-leak, and inference endpoint pre-flight verifier built with the **OpenMinion `0.1.26` Python SDK** for **Cortensor Hackathon #5**.

It solves a daily Cortensor/OSS builder pain point: verifying before pushing a commit or deploying an agent that:
1. The local git working tree and branch state are known (`inspect_git_workspace`).
2. No accidental API keys, GitHub tokens, AWS keys, or private key headers appear in staged or unstaged diffs (`scan_working_tree_secrets`).
3. The target inference endpoint — local Ollama or a Cortensor Router/Portal base URL — is reachable with low latency and expected models (`probe_inference_endpoint`).
4. Optionally writes a persisted markdown audit report under `.cortensor-guard/` only when explicitly approved via OpenMinion's `ActionPolicy` + `approval_callback` (`write_preflight_report`).

---

## Quickstart (Fresh Clone)

Requirements: Python `>=3.11`, [`uv`](https://docs.astral.sh/uv/), and either a local Ollama model (e.g. `qwen2.5:3b` or `gemma4:e4b`) or a Cortensor / hosted OpenAI-compatible provider.

```bash
git clone https://github.com/ULLAS-7/cortensor-minion-guard.git
cd cortensor-minion-guard
uv sync --extra dev
```

Configure a provider once (example with local Ollama; Cortensor Portal/Router works identically via `openminion setup --provider cortensor-portal`):

```bash
uv run openminion setup --provider ollama --model qwen2.5:3b --no-chat
```

Run the offline unit test suite & linter:

```bash
uv run pytest -v
uv run ruff check src tests
```

Run the live agent against the repository and local inference endpoint:

```bash
uv run cortensor-guard --repo . --endpoint http://127.0.0.1:11434/api/tags --timeout 240 --save-report
```

*(Note: If your shell sets `HTTP_PROXY` / `HTTPS_PROXY`, `probe_inference_endpoint` bypasses proxy env vars for loopback hosts (`trust_env=False`), and for OpenMinion provider calls set `NO_PROXY=127.0.0.1,localhost`.)*

---

## How the OpenMinion 0.1 SDK Workflow Works

1. **Scope-Separated `@tool` Surface (`src/cortensor_minion_guard/tools.py`):**
   - `inspect_git_workspace`, `scan_working_tree_secrets`, and `probe_inference_endpoint` are declared `@tool(min_scope="READ_ONLY", idempotent=True)` so OpenMinion's `ActionPolicy` runs them without blocking on interactive confirmation.
   - `write_preflight_report` is declared `@tool(min_scope="WRITE_SAFE", idempotent=False)` so writes are gated behind `build_approval_callback(allow_report_write=...)` and only permitted when `--save-report` is passed.
2. **Two-Stage `Agent` Execution (`src/cortensor_minion_guard/agent.py`):**
   - **Stage 1 (Tool Agent):** `Agent(tools=..., forced_tools=["inspect_git_workspace"])` runs the live probes and optional guarded file write.
   - **Stage 2 (Schema Formatter + Bounded Retry):** If Stage 1 returns prose instead of JSON, an isolated `Agent(output_type=PreflightVerdict, session_id=f"{session_id}-format")` formats the verified evidence into a Pydantic-validated `PreflightVerdict`, with one bounded retry feeding back `AgentOutputValidationError` details if any field fails validation.

---

## Live Model-Backed Run Output

Executed locally on Windows 11 (`Python 3.13.15`, `openminion==0.1.26`, Ollama `qwen2.5:3b`):

Command:
```powershell
$env:NO_PROXY = "127.0.0.1,localhost"
uv run cortensor-guard --repo . --endpoint http://127.0.0.1:11434/api/tags --timeout 240 --save-report
```

Stdout (`PreflightVerdict`):
```json
{
  "verdict": "READY",
  "risk_level": "low",
  "summary": "Repository is ready for the next checks and the inference endpoint is functioning correctly.",
  "checks": [
    {
      "check": "git_workspace",
      "passed": true,
      "detail": "Repository is clean and ready for deployment."
    },
    {
      "check": "secrets_scan",
      "passed": true,
      "detail": "No secrets found in the repository."
    },
    {
      "check": "inference_endpoint",
      "passed": true,
      "detail": "Inference endpoint is functioning correctly."
    }
  ],
  "blockers": [],
  "next_actions": []
}
```
Stderr:
```text
session_id=cortensor-minion-guard-format run_id=e3a957b6f5764960841cfd2aac519953
```

Generated report (`.cortensor-guard/preflight-report.md` written by `write_preflight_report` via `approval_callback`):
```markdown
### Pre-Flight Check Report

- Git Repository Path: C:\Users\ullas\OneDrive\Desktop\open source\cortensor-minion-guard
- Repository Branch: master
- Last Commit: 7f4a19a feat: add cortensor-minion-guard SDK agent, tools, and tests
- Inference Endpoint Status:
  - Status Code: 200
  - Latency: 55.3 ms
  - Models Available: qwen2.5:7b-instruct-q4_K_M, qwen2.5:3b, gemma4:e4b
- No Secrets Found in Working Tree
```

---

## Building Blocks Tested

| OpenMinion 0.1.26 Surface | How Tested | Result |
|---|---|---|
| `@tool(min_scope="READ_ONLY", idempotent=True)` | 3 local repo & HTTP probe tools + `derive_tool_risk_spec` unit test | **Worked** — auto-allowed without confirmation prompt |
| `@tool(min_scope="WRITE_SAFE", idempotent=False)` + `approval_callback` | `write_preflight_report` gated by `--save-report` | **Worked** — wrote `.cortensor-guard/preflight-report.md` only when callback allowed |
| `Agent(..., forced_tools=["inspect_git_workspace"])` | Live Ollama `qwen2.5:3b` & `qwen2.5:7b-instruct-q4_K_M` runs | **Worked with caveat** — smaller 3B models can loop on forced tools unless instructed not to repeat identical calls |
| `Agent(output_type=PreflightVerdict)` + `tools=[...]` | Single-pass vs isolated two-stage formatter | **Mixed** — `Agent._build_payload()` does not forward `output_type` JSON schema to `APIRuntime` when custom `@tool`s are attached, causing prose replies |
| `openminion setup --provider ollama` + `openminion doctor --check-turn` | Live local Ollama runtime (`127.0.0.1:11434`) | **Worked once `NO_PROXY` set** — `httpx` in sandboxed/proxied shells hits `400 Direct IP access is not allowed` against `127.0.0.1` without `NO_PROXY` |

---

## What We Learned (Actionable SDK Feedback)

1. **`Agent(output_type=...)` does not propagate `model_json_schema()` inside `_build_payload()` (`src/openminion/api/agent.py:159-200`):**
   - `Agent` stores `self.output_type` and validates the final string in `_coerce_output()`, but never includes the Pydantic JSON schema in the runtime payload. When custom `@tool`s are present, `OllamaProvider._resolve_ollama_schema_format()` returns `None` and the model falls back to prose (`AgentOutputValidationError`).
   - **Workaround & recommendation:** Separating tool execution from a schema-only `Agent(output_type=..., session_id="...-format")` stage with explicit key instructions in the user message makes structured extraction reliable even on 3B local models. Long-term, `Agent._build_payload()` should attach a structured-output schema hint or forward `output_type` schema to the runtime.
2. **Loopback `http_proxy` footgun during `openminion doctor --check-turn`:**
   - When `http_proxy` is set in the environment, `ProviderHTTPClient` routes `http://127.0.0.1:11434` through the proxy, causing `HTTP 400 Bad Request` (`Direct IP access is not allowed`) unless `NO_PROXY=127.0.0.1,localhost` is configured. Disabling `trust_env` for loopback provider base URLs (or warning in `doctor`) prevents confusing `PROVIDER_ERROR` failures on local Ollama / Cortensor Router setups.
3. **Default `chat_turn_timeout_seconds` (`90s`) is tight for multi-tool CPU inference:**
   - Passing `timeout_seconds=240.0` explicitly on `agent.run(...)` and handling `TurnTimeoutError` in the CLI avoids abrupt crashes on local 7B+ models.
4. **Validated existing open issues while inspecting `openminion==0.1.26`:**
   - Confirmed `#1124`/`#1105` (`@tool(min_scope=...)` unvalidated casing/typos, tracked by open PR `#1127`) and `#1123` (`AgentOutputValidationError` losing turn metadata, tracked by open PR `#1001`).
