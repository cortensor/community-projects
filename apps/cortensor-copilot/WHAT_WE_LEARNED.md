# What We Learned — Actionable Product Feedback for OpenMinion & Cortensor

## 1. What Worked Exceptionally Well
- **Security-First `@tool` Design:** Defaulting bare `@tool` to `WRITE_SAFE` and auto-allowing only `@tool(min_scope="READ_ONLY", idempotent=True)` maps naturally to real infrastructure copilots. Keeping the decorated function directly callable makes pytest authoring fast and idiomatic.
- **First-Class Cortensor Presets in `setup_catalog.py`:** Having dedicated `cortensor-portal` and `cortensor-router` presets with explicit `session_id` pooling and `precommit_timeout_seconds` gives Cortensor builders an immediate head start over generic LangChain/OpenAI wrappers.
- **Composable `APIRuntime` + `subagent()` + Pydantic `output_type`:** Sharing one `APIRuntime` across a multi-agent triage pipeline keeps SQLite migrations, posture telemetry, and session state unified without boilerplate.

## 2. Top 6 Actionable Product Improvements for Cortensor Builders

1. **Fix Portal vs. Router Parity Across Ingress Timeouts and Health Probes (Bugs #1 & #2):**
   - Today, `cortensor-portal` runs through the `openai` transport adapter while `cortensor-router` runs through the `cortensor` adapter. Because timeout floors (`timeout.py`) and doctor checks (`probes.py`) branch on `provider_name == "cortensor"` instead of resolved `provider_identity.service_vendor == "cortensor"`, Portal users hit unexpected 45s `TurnTimeoutError` failures even right after running `openminion setup --provider cortensor-portal`.
   - **Recommendation:** Unify Cortensor vendor detection via a shared helper (`is_cortensor_provider(provider_name, provider_cfg)`) used across `adapter.py`, `timeout.py`, and `health/probes.py`.

2. **Expose Structured Brain Call Overhead Clearly for Slow Decentralized Routers:**
   - During end-to-end tracing of a single `Agent.run()` turn with 4 read-only tools, OpenMinion's adaptive brain issued **8+ sequential LLM calls** (initial decide, tool execution round, freshness classifier ×2, finalization status, closure judge).
   - On a local GPU or fast cloud API this completes in `<2s`; on decentralized Cortensor inference (where each completion can take 10–40s), 8 serial LLM round-trips per turn can multiply wall-clock latency to `>3 minutes` and burn router sessions quickly!
   - **Recommendation:** Add a first-class **`low_roundtrip` / `cortensor_fast_brain`** profile option that skips auxiliary freshness/closure LLM hops when `output_type` is deterministic Pydantic JSON or when `forced_tools` already succeeded deterministically.

3. **Clarify & Optionally Propagate `approval_callback` Across `Handoff` Boundaries:**
   - When a parent coordinator delegates via `Handoff(target=child)` and the operator approves `transfer_to_child`, nested `WRITE_SAFE` tools inside `child` pause separately because parent `approval_callback` is not automatically forwarded.
   - **Recommendation:** Document this security boundary explicitly in `examples/sdk/delegation.py` and optionally add `propagate_approvals: bool = False` on `Handoff` so builders can opt in consciously.

4. **Preserve Explicit `None` Values Through Tool Validation (Bug #3):**
   - Many real DevOps/Cortensor tools take optional nullable overrides (`session_id: int | None = None`, `limit: int | None = 10`). Switching `registry_toolspec.py:99` from `exclude_none=True` to `exclude_unset=True` prevents silent parameter corruption when an LLM explicitly passes `null`.

5. **Provide a Built-in Offline Mock / Replay Harness for Cortensor Builders:**
   - Building deterministic CI tests for OpenMinion agents currently requires reverse-engineering internal `submit_output` schemas (`ClosureJudgment`, `FinalizationStatus`). Shipping an official `openminion.testing.LocalReplayProvider` (or documenting the exact `submit_output` titles) would dramatically accelerate hackathon & CI onboarding.

6. **Live Cloud-Model Interoperability Findings (Tested on OpenAI-Compatible Gateways & Free/Flash Cloud Models):**
   - **Adaptive Closure-Judge Error Masking (`finalization.py:152-156`):** When a cloud model (e.g., `oc/hy4-flash-free`) executes tools and produces a response but fails the extra internal `ClosureJudgment` schema check, OpenMinion replaces the reply with `[act] closure judgment unavailable; turn marked unverified and stopped...` — causing `Agent._coerce_output()` (`api/agent.py:274`) to raise a misleading `AgentOutputValidationError` instead of a typed closure-judge error.
   - **Explicit `"stream": false` in Non-Streaming OpenAI Requests:** OpenMinion's `OpenAIProvider` omits `"stream": false` on non-streaming `/v1/chat/completions` calls. Some OpenAI-compatible multi-provider gateways (e.g., `9Router`) emit streaming/concatenated frames unless `"stream": false` is explicitly set. We shipped a lightweight `OpenAIGatewayCompatProxy` (`cortensor_copilot/ninerouter_compat.py`) as a clean workaround and recommend sending explicit `"stream": false` upstream in `OpenAIProvider`.
