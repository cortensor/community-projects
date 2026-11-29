# Reproducible Findings & Bug Reports — `openminion==0.1.24`

- **Package Version:** `openminion==0.1.24` (installed editable from `OpenMinion/openminion` `main` on 2026-11-29)
- **Environment:** Windows 11 (AMD64), Python `3.14.7`, Ollama `0.40.19`, local model `qwen2.5:3b`, NVIDIA RTX 5070 Ti Laptop GPU (12 GB VRAM)
- **All outputs below are sanitized from real local runs (zero secrets).**

---

## Finding #1 — `openminion setup --provider ollama` defaults to `tool_call_strategy: "fallback"`, silently bypassing `forced_tools` & write-tool approval gates

- **Severity:** High (silent correctness & safety regression for local Ollama builders)
- **Repro steps:**
  1. Run `openminion setup --provider ollama --model qwen2.5:3b --no-chat` (writes `"tool_call_strategy": "fallback"` into `.openminion/agents.json`).
  2. Run `python -m cortensor_router_doctor.cli remediate --mode write --approval deny`.
  3. Change `providers.ollama.tool_call_strategy` from `"fallback"` to `"native"` in `.openminion/agents.json` and re-run the exact same command.
- **Expected behavior:** Both runs invoke the forced tool (`write_remediation_runbook`), trigger `approval_callback`, and return `respond_kind=policy_confirmation_prompt` (`Confirmation denied. The action was not run.`).
- **Actual behavior:**
  - Under default `"fallback"`: `approval_callback` is **never invoked**, `respond_kind=assistant`, and `qwen2.5:3b` hallucinates *"The remediation runbook has been written..."* while `runbook_exists=False`.
  - Under `"native"`: `approval_callback` fires immediately (`requested tool=write_remediation_runbook id=call_jiar2fos args_keys=['markdown_body', 'output_path']`), `deny` blocks execution cleanly, and `allow_once` writes `remediation-runbook.md` (`runbook_exists=True`) while blocking a duplicate second call (`call_ybgrwc1u`).
- **Evidence:** Compare `examples/run3_approval/write-deny.log` and `examples/run3_approval/write-allow.log`.

---

## Finding #2 — `Agent(output_type=BaseModel)` validates post-hoc without sending `model_json_schema()` to the provider

- **Severity:** Medium–High (breaks Pydantic structured output out-of-the-box on smaller/local models)
- **Code location:** `src/openminion/api/agent.py` (lines 179–180, 254–275)
- **Repro steps:**
  1. Construct `subagent(parent, instructions="Convert telemetry to IncidentReport JSON", output_type=IncidentReport)`.
  2. Run against `ollama/qwen2.5:3b`.
- **Expected behavior:** OpenMinion passes `IncidentReport.model_json_schema()` to Ollama's `format` parameter (or appends the schema fields to the system prompt) so the model knows the required field names.
- **Actual behavior:** Only `override_system_prompt` is sent; `model_validate_json()` runs post-hoc and raises `AgentOutputValidationError` because the model invents keys (`incident_id`, `timestamp`, `log_summary`) instead of the Pydantic fields (`overall_status`, `summary`, `findings`, `immediate_actions`, `confidence`). Duplicating the 5-key template explicitly in the user prompt immediately makes validation succeed (`examples/run1_audit/incident-report.json`).

---

## Finding #3 — Conversational `Agent(tools=None)` leaks internal `act_loop_adaptive` error when Ollama uses `tool_call_strategy: "native"`

- **Severity:** Medium (leaks runtime internals into user-facing `result.text` with exit code `0`)
- **Repro steps:**
  1. Set `providers.ollama.tool_call_strategy = "native"`.
  2. Run `python -m cortensor_router_doctor.cli followup --session cortensor-audit-v3` (which uses `Agent(session_id=...)` with `tools=None`).
- **Expected behavior:** Plain-text conversational answer referencing prior session context (and a clean "no context" answer in the isolated session).
- **Actual behavior:** Both turns return exit code `0` with:
  ```text
  openminion: act_loop_adaptive does not expose tool 'review.diff' in the current loop. Activate it before use.
  ```
- **Evidence:** Captured verbatim in `examples/run2_session/followup.log`.

---

## Finding #4 — False-positive `world-writable` / `chmod 750` security warnings on Windows NTFS in `openminion doctor`

- **Severity:** Low–Medium (noisy warnings on every Windows install)
- **Repro steps:**
  1. On Windows 11, run `openminion setup --provider ollama --model qwen2.5:3b --no-chat`.
  2. Run `openminion doctor --check-turn --json`.
- **Expected behavior:** Windows NTFS directories are either checked via Windows ACLs or noted as `INFO` (not `WARN` with Unix `chmod` advice).
- **Actual behavior:** Emits `WARN` (`security.filesystem.memory_permissions`):
  `"Path is world-writable: ...\\.openminion\\memory"` with remediation `"Restrict permissions (for example chmod 750 on dirs, 640 on files)."`

---

## Finding #5 — `openminion doctor --check-turn --json` outputs 275 KB stdout + 20.8 KB `INFO` bootstrap logs on stderr, and SDK `result.text` prepends `"openminion: "`

- **Severity:** Low–Medium (DX & scripting friction)
- **Observed metrics:**
  - `openminion doctor --check-turn --json` produced **275,650 bytes** on stdout and **20,874 bytes** of `INFO openminion.modules.tool.bootstrap` logs on stderr. When stderr is merged (`2>&1` in CI/PowerShell), `json.loads()` fails immediately with `JSONDecodeError`.
  - Programmatic SDK responses (`AgentRunResult.text`, `TurnResponse.final_text`, `AgentOutputValidationError.raw_text`) begin with `"openminion: "`, requiring callers to strip the console agent prefix.
