# Building Blocks Tested — OpenMinion `0.1.25` (Commit `a9a798c`)

## 1. SDK Building Blocks Matrix

| Building Block | API Surface Used | Status | Observed Behavior & Findings |
|---|---|---|---|
| **Shared Application Runtime** | `APIRuntime.from_config_path`, `runtime_posture()`, `runtime.close()` | **Works well** | Clean lifecycle, SQLite storage auto-migrations (v1–v10), and rich posture diagnostics. |
| **Custom `@tool` Registration & Scope Policy** | `@tool(min_scope="READ_ONLY", idempotent=True)` & `@tool(min_scope="WRITE_SAFE", idempotent=False)` | **Works — 1 High SDK Bug Found (Bug #3)** | Decorated callables remain directly callable in unit tests (great DX!). However, `execute_tool_spec_call` dumps `parsed.model_dump(exclude_none=True)`, breaking nullable required params (`T \| None`) and silently corrupting nullable defaulted params (`limit: int \| None = 10` called with `None` silently executes as `10`). |
| **Structured Pydantic `output_type`** | `Agent(..., output_type=ReadinessAuditReport)` & `RemediationPlan` | **Works well** | Cleanly extracts balanced JSON from assistant responses and raises typed `AgentOutputValidationError` on schema mismatches. |
| **Bounded `subagent()` Delegation** | `subagent(parent, name="remediation-architect", output_type=RemediationPlan, timeout_seconds=120)` | **Works well** | Shares parent `APIRuntime` cleanly with isolated transcript context. |
| **`Handoff` & `approval_callback`** | `Handoff(target=patch_executor)`, `approval_callback(tool_name, args, approval_id)` | **Works — 1 Bug (Bug #5) + 1 UX Gap** | `deny` blocks delegation cleanly before target execution. Two findings: (1) `Handoff.resolved_description()` raises `IndexError` on whitespace-only target instructions (`handoff.py:154-160`); (2) parent `approval_callback` is not propagated into nested `WRITE_SAFE` tools executed inside the handoff target, requiring explicit child authorization. |
| **Cortensor Router & Portal Providers** | `CortensorProvider`, `build_provider_setup("cortensor-portal")`, `resolve_timeout_seconds`, `_cortensor_completion_mode` | **3 Critical/High Bugs Found (Bugs #1, #2, #4)** | First-class presets exist in `setup_catalog.py`, which is a huge plus—but 3 concrete bugs in URL normalization, Portal turn timeout clamping, and empty-result retry handling affect real Cortensor deployments immediately (details below). |

---

## 2. Five Verified, Reproducible Upstream Bugs in OpenMinion `0.1.25`

Every bug below is deterministically reproduced in [`tests/test_upstream_bug_repros.py`](tests/test_upstream_bug_repros.py) (`pytest -v tests/test_upstream_bug_repros.py` — 6/6 repros pass on untouched `openminion 0.1.25`, commit `a9a798c2e2ee2c6b0667b66fdb67803b044f1475`: Bugs #1–#5 + Finding #6) and paired with surgical fix patches in `patches/`.

### Bug #1 (CRITICAL): Cortensor URL Doubling (`/chat/chat/completions`), Auto-Mode Misclassification & Dead Code
- **Files:**
  - `src/openminion/modules/llm/providers/cortensor/adapter.py:818-825` (`_resolve_api_mode`)
  - `src/openminion/modules/llm/providers/cortensor/adapter.py:833-839` (`_resolve_openai_chat_url`)
  - `src/openminion/services/health/probes.py:338-342` (`_cortensor_completion_mode`)
- **What fails:**
  1. `_resolve_openai_chat_url("https://api.cortensor.app/v1/chat/completions")` strips `"/completions"` first (`line 835`), making `if normalized.lower().endswith("/chat/completions")` (`line 837`) mathematically unreachable and returning **`https://api.cortensor.app/v1/chat/chat/completions`**.
  2. `_resolve_api_mode(configured_mode="auto", base_url="https://api.cortensor.app/v1/chat/completions")` misclassifies OpenAI chat URLs as `"cortensor_completion"`.
  3. `_resolve_api_mode(configured_mode="auto", base_url="http://127.0.0.1:8080/api/v2/completions/")` (trailing slash) misclassifies completion URLs as `"openai_chat"`.
  4. `services/health/probes.py:338-342` (`openminion doctor`) shares the exact same `endswith("/completions")` bug.
- **Fix:** Normalize `urlparse(base_url).path.rstrip("/")` and check `endswith("/chat/completions")` *before* `endswith("/completions")` in both `cortensor/adapter.py` and `health/probes.py`.

### Bug #2 (CRITICAL): Cortensor Portal 480s Timeout Silently Clamped to 45s + `NaN`/`Inf` Validation Bypass
- **File:** `src/openminion/services/runtime/ingress/timeout.py:17-70`
- **What fails:**
  1. `openminion setup --provider cortensor-portal` configures `providers.openai.timeout_seconds = 480` (with `provider_identity.service_vendor = "cortensor"`), yet `_minimum_api_turn_timeout_for_provider()` exits early when `provider_name != "cortensor"` (`line 59`). All SDK `Agent.run()` / `APIRuntime` turns against Cortensor Portal therefore abort with `TurnTimeoutError` at **`45.0s`** (`gateway.api_turn_timeout_seconds`).
  2. Per-agent `provider_config_overrides` are ignored at `line 63`, which reads unmerged `config.providers.cortensor`.
  3. `resolve_timeout_seconds()` checks `timeout <= 0` without `math.isfinite(timeout)`, accepting `"nan"` and `"inf"`.
- **Fix:** Inspect merged runtime provider config for `service_vendor == "cortensor"` / `api.cortensor.app` host on `openai` adapter (honoring `timeout_seconds + 5`), and enforce `math.isfinite(timeout)`.

### Bug #3 (HIGH): `@tool` Execution Strips Explicit `None` Arguments (`exclude_none=True`)
- **File:** `src/openminion/modules/tool/runtime/registry_toolspec.py:97-99`
- **What fails:** `_validated_tool_arguments()` returns `parsed.model_dump(exclude_none=True)`, removing every explicitly supplied `None` key before `@tool`'s `_handler()` re-validates arguments:
  - Required nullable parameter (`label: str | None`) called with `{"label": None}` crashes with `ValidationError: label Field required`.
  - Defaulted nullable parameter (`limit: int | None = 10`) called with `{"limit": None}` silently executes with **`limit=10`**!
- **Fix:** Use `parsed.model_dump(exclude_unset=True)` so explicitly provided `None` values are preserved while unset optional parameters remain omitted.

### Bug #4 (HIGH): `CortensorProvider.complete()` Raw `AssertionError`, Unreachable `trace_id` Retry Error Enrichment, and Ignored Config Fields
- **File:** `src/openminion/modules/llm/providers/cortensor/adapter.py:84-87, 143-199, 292, 579, 619-621`
- **What fails:**
  1. `empty_result_max_attempts=0` skips the retry loop and crashes with raw `AssertionError` at `line 198`.
  2. On the final retry attempt, `attempt < empty_result_max_attempts` is `False`, so `line 183` re-raises bare `exc`, leaving the `trace_id` / `attempts` enrichment block (`lines 185-196`) unreachable.
  3. `del tool_call_strategy` (`line 292`) discards configured `tool_call_strategy`, and `line 579` hardcodes `"prompt_type": 1` instead of reading configured `prompt_type`.
- **Fix:** Clamp `empty_result_max_attempts` via `_resolve_positive_int`, enrich final exhaustion errors with `trace_id` & `attempts`, and forward `tool_call_strategy` and `prompt_type` cleanly.

### Bug #5 (MEDIUM): `Handoff.resolved_description()` `IndexError` on Whitespace-Only `instructions`
- **File:** `src/openminion/api/handoff.py:154-160`
- **What fails:** `str(instr).strip().splitlines()[0] if instr else ""` evaluates `if instr` on unstripped `"   \n  "` (truthy), then indexes `[0]` on `[]` → `IndexError`.
- **Fix:** Strip first (`stripped = str(instr).strip(); first_line = stripped.splitlines()[0] if stripped else ""`).

### Finding #6 (HIGH — Live Cloud-Model Interoperability): `ClosureJudgment.final_answer` Rejects Raw JSON Objects + `evaluator.py:261` `max_tokens=1200` Cap
- **Files:**
  - `src/openminion/modules/brain/schemas/closure.py:59` (`final_answer: str | None = None`)
  - `src/openminion/modules/brain/execution/runtime/closure/evaluator.py:261` (`budget={"max_tokens": min(1200, ...)}`)
  - `src/openminion/modules/brain/loop/adaptive/finalization.py:152-156` (`_closure_unverified_result`)
- **What fails live on real cloud models (`oc/hy4-flash-free`, `ocg/deepseek-v4.1-flash`, `ocg/glm-5.3-flash`, `ocg/minimax-m3`):**
  1. When an `Agent(..., output_type=BaseModel)` requests raw JSON, real LLMs often emit a JSON object (`dict`) for `ClosureJudgment.final_answer` inside `submit_output` rather than an escaped JSON string, OR exceed the hardcoded `max_tokens=1200` closure budget when combining reasoning tokens + structured JSON.
  2. `_evaluate_closure_or_unverified()` catches the exception and discards the completed turn with `[act] closure judgment unavailable; turn marked unverified and stopped.`, which `Agent._coerce_output()` then masks as `AgentOutputValidationError`.
- **Verified Workaround & Recommended Upstream Fix:** Prefixing structured answers with a prose header + fenced ` ```json ` block keeps `final_answer` as `str` (while `Agent._coerce_output()` extracts the JSON cleanly) — enabling our full 3-stage `minimax-m3` live run (`live-9router-run-evidence.json`, 20 HTTP 200 hops, `163.07s`). Upstream should add a `@field_validator("final_answer", mode="before")` coercing `dict`/`list` via `json.dumps()` and raise/make configurable the `1200` closure `max_tokens` floor.
