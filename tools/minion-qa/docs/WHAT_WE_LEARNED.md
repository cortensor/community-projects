# What We Learned — Actionable Feedback for OpenMinion 0.1

Building MinionQA end-to-end against `openminion==0.1.26` surfaced concrete friction points and straightforward improvements for the SDK and Cortensor builder workflow.

## Upstream Bug Reports & Fix PR Submitted

- **Issue [#1168](https://github.com/openminion/openminion/issues/1168) + Fix PR [#1169](https://github.com/openminion/openminion/pull/1169):** `Agent._coerce_output()` previously stopped at the *first* `{...}` substring in the model reply. When a model includes a brief JSON snippet in prose or emits a `respond` tool-call envelope (`{"name": "respond", "arguments": {"text": "..."}}`), Pydantic coercion failed even when the valid `output_type` JSON appeared immediately afterward. PR #1169 scans subsequent balanced JSON candidates and unwraps `respond` envelopes, with unit tests.
- **Issue [#1170](https://github.com/openminion/openminion/issues/1170):** `Agent(instructions=...)` asking for raw JSON overrides the internal system prompt and trips `brain.closure_gate.invalid_structured_output` (`brain.fail_closed.judge_invalid_output`), especially when large tool outputs exceed the judge's 1,200-token `mission_snapshot` cap and evict `toolsum` evidence.

## Actionable SDK Recommendations

1. **Document or make `APIRuntime` custom-tool registration safe without deadlocks:**
   `temporary_registration_scope()` holds a registry lock that blocks background turn execution if kept open while streaming `handle.stream()`. Either release the write lock after registering tools (using reference-counted cleanup on exit) or expose a first-class `runtime.register_tools([...])` helper.
2. **Distinguish `approval` lifecycle chunk kinds (or document `phase == "requested"`):**
   `handle.stream()` emits multiple `chunk.kind == "approval"` events per approval (`requested` and resolution updates). SDK examples should highlight checking `chunk.data.get("phase") == "requested"` before calling `handle.resolve_approval()`, or emit separate `approval_requested` / `approval_resolved` chunk kinds.
3. **Align `min_scope="POWER_USER"` with interactive `allow_once` approval:**
   When an operator explicitly approves a `POWER_USER` tool via `allow_once`, denying it afterward for missing `tool.execute.elevated` is surprising. Either surface that an elevated scope cannot be granted via `allow_once` *before* prompting, or document `WRITE_SAFE` / `dangerous=True` as the intended approval-gated scopes.
4. **Guard `closure_gate` context budgets against large tool summaries:**
   When a tool returns ~2,000 tokens, `mission_snapshot` consumes the entire 1,200-token judge budget and drops `toolsum` segments, causing false-negative `fail_closed` stops. Truncating `mission_snapshot` separately from `toolsum` would preserve tool evidence for the closure judge.
5. **Make `observed_at` freshness expectations explicit in `@tool` docs:**
   Returning an ISO-8601 `observed_at` field from read-only tools immediately eliminated extra freshness-verification turns. Documenting this convention (or optionally stamping tool execution time automatically) would improve first-run reliability for SDK builders.
6. **Preserve structured output when `Agent(instructions=...)` is used:**
   Appending user `instructions` to OpenMinion's system prompt rather than replacing it wholesale (`override_system_prompt`) would prevent developer prompts from accidentally breaking internal router and closure-judge formatting contracts.
