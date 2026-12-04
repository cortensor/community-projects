# What We Learned — Actionable Product Feedback for OpenMinion & Cortensor

Building **ReleaseGate Minion** on `openminion==0.1.25` with real model-backed runs uncovered six concrete, high-impact improvements that would immediately benefit OpenMinion SDK builders and Cortensor Router / Portal workloads:

## 1. Typed `Agent(output_type=BaseModel)` Breaks When `approval_callback` Denies a Tool
- **What happened:** In [`repro/approval_denied_typed_output.py`](./repro/approval_denied_typed_output.py), when a typed agent invokes a `WRITE_SAFE` tool and `approval_callback` returns `False`, OpenMinion short-circuits the turn and sets `raw["body"] = "<agent>: Confirmation denied. The action was not run."`. `Agent._coerce_output()` then tries to parse that plain string as JSON and raises `AgentOutputValidationError`.
- **Actionable suggestion:** Either (a) feed `"Tool <name> was denied by user policy"` back to the model as a structured tool error so the agent can complete its typed JSON response cleanly (e.g., setting `report_written=false`), or (b) raise a dedicated public `ApprovalDeniedError` (or mark `run_state="confirmation_denied"` and skip `output_type` coercion).

## 2. `Agent(output_type=BaseModel)` Should Inject Schema & Strip `<agent>:` Prefix Before Validation
- **What happened:** `Agent._build_payload()` does not pass `output_type.model_json_schema()` into the runtime prompt or enable provider-native JSON/structured-output mode. In addition, `APIRuntime.run_turn()` prepends `"release_gate: "` to `raw["body"]`, guaranteeing that `BaseModel.model_validate_json(text)` fails on the first pass and always falls back to `_extract_json_object()`.
- **Actionable suggestion:** Automatically append a concise schema instruction (or pass `response_format` when supported) when `output_type` is a Pydantic `BaseModel`, and strip/avoid prefixing `body` with `<agent>:` for programmatic `Agent` SDK callers (`deliver=False`).

## 3. LLM Call Amplification (8–9 LLM Calls per Single Audit Turn) Hurts Decentralized Inference Latency
- **What happened:** Real telemetry from `runs/run_01_leaked_denied.json` (`llm_call_counts_by_purpose`) shows a single 3-tool audit turn invoked **8 LLM calls (`24,158` input tokens, `1,049` output tokens)**:
  - `entry: 2`, `freshness_classify: 1`, `act: 3`, `judge: 1`, `reflect: 1`.
- **Why this matters for Cortensor:** On a local RTX 5060, 8 sequential calls took `~11.8s`. Over a decentralized inference network like **Cortensor Router / Portal** (where per-request validation + routing latency is much higher than localhost), 8 LLM calls per turn multiplies end-to-end latency and token cost dramatically.
- **Actionable suggestion:** Expose a lightweight `execution_profile="direct"` (or `enable_reflection=False`, `enable_freshness_classify=False`) option on `Agent` / `OpenMinionConfig` so deterministic tool-calling workflows run in 2–3 LLM calls instead of 8–9.

## 4. `session_id` Reuse Silently Forks a New Thread Unless `thread_id` Is Explicitly Passed
- **What happened:** Reusing the exact same `session_id` across Turn 1 and Turn 3 yielded `thread_decision_action: "fork_thread"`, `thread_decision_reason: "settled_without_resume"`, and `prior_context_present: "false"`. Resuming required explicitly threading `thread_id=result1.thread_id` into subsequent `agent.run()` calls.
- **Actionable suggestion:** Document `thread_id` clearly in the quickstart for multi-turn `Agent` usage, or default to resuming the latest active thread when the same `Agent` instance runs a follow-up turn with the same `session_id`.

## 5. `Handoff` Delegate Tools Should Inherit Minimum Scope From Target Agent's Tools
- **What happened:** `Handoff(target=security_reviewer)` triggered `approval_callback` confirmation even though `security_reviewer` only exposed a `READ_ONLY` tool (`scan_secrets_and_hygiene`).
- **Actionable suggestion:** Derive `Handoff` tool scope automatically from the target agent's highest tool scope (e.g., `READ_ONLY` when all target tools are `READ_ONLY`), avoiding unexpected approval prompts on read-only delegation.

## 6. Fast-Fail `ProviderError` on Connection Refused & Clean Up Missing Memory Span Credits
- **What happened:** Two subtle runtime polish items:
  1. Pointing `OllamaProviderConfig.base_url` to an unreachable local port (`127.0.0.1:19999`) retried until `TurnTimeoutError` (`5.9s`) rather than immediately surfacing `ProviderError`.
  2. Reusing sqlite storage across runs emitted repeated `WARNING openminion.modules.context.service: context selection credit failed id=mem_...: record not found` warnings when crediting stale memory spans.
- **Actionable suggestion:** Treat TCP connection-refused on loopback endpoints as non-retryable (raise `ProviderError` immediately) and guard missing memory span IDs gracefully during context credit updates.
