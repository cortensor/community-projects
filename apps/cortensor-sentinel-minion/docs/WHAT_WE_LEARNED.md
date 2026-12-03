# What We Learned Building on OpenMinion `0.1.25`

While building `CortensorSentinel` on `openminion==0.1.25`, we treated every friction point as a falsifiable engineering hypothesis, traced it into OpenMinion's source tree, and upstreamed a focused fix where we confirmed a genuine SDK defect.

---

## 1. Confirmed Upstream Bug & Fix PR: Shared `@tool` Collision on Shared `APIRuntime`
- **Upstream Issue**: https://github.com/openminion/openminion/issues/973
- **Upstream Fix PR (`base: dev`)**: https://github.com/openminion/openminion/pull/974

### What Happened
When an application owns a single `APIRuntime` (as recommended by `src/openminion/api/README.md`) and passes a shared `@openminion.tool` function (e.g., `probe_endpoint_health`) to both a parent `Agent` and a same-thread `Handoff(target=child)` or `subagent(parent, tools=[probe_endpoint_health])`, invoking the handoff during `parent.run()` immediately raises:

```text
openminion.modules.tool.errors.ToolRuntimeError: ('INVALID_ARGUMENT', 'Tool already registered: probe_endpoint_health', {'tool': 'probe_endpoint_health'})
```

### Root Cause
In `src/openminion/api/agent.py`, `Agent._register_tools_for_run` documents that it returns only `(tool_names, profile_ids)` newly added by the current call so `_unregister_tools` never removes pre-existing registrations. While `registry.exposure_service.register_profiles(...)` already skips pre-existing identical exposure profiles, `_register_tools_for_run` called `registry.add(spec)` unconditionally. Moreover, `ToolRegistry.add` wraps committed `ToolSpec.handler` via `_wrap_runtime_handler`, so comparing raw `.handler` references without `inspect.unwrap(...)` would miss identical `@tool` declarations.

### How We Worked Around It Locally & Fixed It Upstream
- **In `CortensorSentinel`**: our `remediation_auditor` `subagent()` operates on the compact SHA-256 telemetry digest without re-registering the parent's active `@tool` callables during the same nested turn, while Probe `P05` (`probes/run_probes.py`) deterministically reproduces `#973`.
- **Upstream (`openminion/openminion#974`)**: we updated `Agent._register_tools_for_run` to reuse an existing `ToolSpec` when `inspect.unwrap(existing.handler) is inspect.unwrap(spec.handler)` and `existing.args_model is spec.args_model`, preserving temporary `prompt_visible_runtime_name` and `temporary_tool_risks` scoping while still raising `ToolRuntimeError` when two *distinct* tools clash on the same name (`91/91` tests in `tests/api/test_agent.py` & `tests/api/test_handoff.py` passing).

---

## 2. Verified `0.1.25` Improvement: Entry `task_update` Sidecar Stripping
Earlier Hackathon #5 projects reported that `@openminion.tool`'s generated Pydantic args model (`ConfigDict(extra="forbid")`) rejected the brain's injected `task_update` entry field. Tracing `src/openminion/modules/brain/loop/context/task_context.py` in `0.1.25` confirmed that `resolve_entry_task_update` now validates and strips `task_update` before replaying tool arguments into `_handler`. Pairing `@tool` with `"tool_call_strategy": "hybrid"` in `agents.local-gguf.json` also avoids `llama.cpp` GBNF regex compilation issues on complex schemas.

---

## 3. Compact Local Models (`1.5B`) + Deterministic Reconciliation
Running a real open-weights `Qwen2.5-1.5B-Instruct` GGUF model via `llama-server --jinja` showed two clear behavioral traits:
1. With `forced_tools=["probe_endpoint_health"]`, the 1.5B model reliably executes the first live JSON-RPC tool call and incorporates real latency and SHA-256 digests into its summary, but often stops after probing the first endpoint rather than looping through all 3 endpoints in a single turn.
2. Separating **model judgment** from **completeness guarantees** solved this cleanly: `SentinelOrchestrator` lets the OpenMinion coordinator execute its live model-backed `@tool` turn, deterministically reconciles any unprobed targets into `SentinelStore` so zero endpoints are ever skipped, and invokes a dedicated `forced_tools=["stage_failover_plan"]` turn gated by `approval_callback` whenever a `CRITICAL` endpoint is present.

---

## 4. ActionPolicy Risk Classification, Interrupted Session Poisoning, & Fail-Closed Closure Judge (`0.1.25`)
- **`@tool(dangerous=True)`**: automatically maps to `RiskClass = "destructive"` (`reversibility = "irreversible"`, `default_confirm = True`) inside `PolicyCtl`, cleanly firing `approval_callback(tool_name, args, approval_id)` without custom middleware.
- **Interrupted Turn Session State (`task_context_needs_update`)**: when an earlier turn on a `session_id` aborts via `TurnTimeoutError` or context-window HTTP 400 (`-c 4096` vs `-c 16384`), OpenMinion marks `state.task_context_needs_update = True` on that SQLite session (`task_entry.py:296`), causing subsequent turns on the same `session_id` to reply `"Please restate the current task and its required conditions."` Scoping `session_id` per run or clearing stale incomplete sessions avoids cross-run lockouts.
- **Fail-Closed Adaptive Closure Judge (`Refs #905` in `0.1.25`)**: on compact `1.5B` local models under `"tool_call_strategy": "fallback"`, multi-turn follow-up calls occasionally surface `[act] closure judgment unavailable; turn marked unverified and stopped`, confirming `0.1.25`'s new fail-closed closure judge guard works as documented while earlier tool side effects remain durably persisted in SQLite.
- **Stable Session IDs**: Python's built-in `hash()` is salted per process (`PYTHONHASHSEED`), breaking cross-invocation session continuity; deriving `session_id = f"sentinel-{sha256(scope)[:12]}"` keeps multi-turn `ask_followup()` deterministic.
