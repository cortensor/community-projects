# Issue triage — openminion/openminion

Generated: 2026-12-02T02:20:18Z · 10 issue(s) triaged · via the OpenMinion SDK (GitHub Issue Triage Agent)

## Summary

| # | Title | Category | Priority | Needs info |
|---|-------|----------|----------|------------|
| #905 | brain: fail closed when the closure judge raises | bug | P1 | no |
| #907 | runtime: remove Pyodide from the sandbox registry and mark it untrusted | bug | P1 | no |
| #909 | forced_tools can end a turn with 0 tool calls and an ungrounded refusal; `tool <name>` direct request also does not execute | bug | P1 | no |
| #913 | runtime: persist audit events and record kill-switch interventions | feature | P1 | no |
| #922 | config: a profile whose `name` differs from its key fails the first Agent.run with "Unknown agent profile '<name>'" | bug | P1 | no |
| #910 | approvals: persist pending approval requests and add a restart-safe pending list | feature | P2 | no |
| #912 | The provider config cannot add a request header, so a provider that requires one refuses every turn | feature | P2 | no |
| #915 | memory: add a manual memctl consolidate command over the existing cycle | feature | P2 | no |
| #917 | [0.1.24] CortensorProvider ignores config tool_call_strategy in completion prompt, crashes on non-positive empty_result_max_attempts, and skips EMPTY_PAYLOAD exhaustion diagnostics | bug | P2 | no |
| #918 | [0.1.24] Agent.__init__ accepts duplicate decorated @tool functions and @tool/Handoff name collisions, crashing later at Agent.run() | bug | P2 | no |

## Details

### #905 — brain: fail closed when the closure judge raises

- Link: https://github.com/openminion/openminion/issues/905
- Category: bug · Priority: P1 · Needs info: no
- Rationale: The closure gate fails open: exceptions from the judge are swallowed and the turn reaches BRAIN_STATE_DONE with judgment=None, so a safety verdict can be skipped silently.
- Draft reply:

  > This is a fail-open in a safety gate, so it should move up the queue: `_finalize_success` catches everything from `evaluate_turn_closure()`/`apply_closure_judgment()`, sets `judgment = None`, `disposition = ""`, and continues to `BRAIN_STATE_DONE`. Make it fail closed — raise, or return a blocked/error disposition that carries the exception — and apply the same handling in `_maybe_close_from_blocked_outcome`. A test that injects a raising judge and asserts the turn never completes with an empty disposition would lock this down.

### #907 — runtime: remove Pyodide from the sandbox registry and mark it untrusted

- Link: https://github.com/openminion/openminion/issues/907
- Category: bug · Priority: P1 · Needs info: no
- Rationale: PyodideSandboxAdapter runs user Python under deno --allow-all with a CDN-loaded runtime and is registered as a selectable sandbox, which is a security boundary mislabel rather than a real isolation primitive.
- Draft reply:

  > Agreed, and let's be explicit that `deno run --allow-all` around user-supplied Python is not an isolation boundary: it hands filesystem, environment, network and process access to the wrapper, and the runtime itself comes from a CDN. Proposed: remove `PyodideSandboxAdapter` from the factory registry, keep the class importable but mark it `trusted=False`/experimental so it can't be selected as a sandbox, and raise a clear error if anyone requests it. Add a test asserting the factory rejects it and a docs note explaining why; if we want Pyodide back later it needs a restricted allow-list and a pinned local runtime.

### #909 — forced_tools can end a turn with 0 tool calls and an ungrounded refusal; `tool <name>` direct request also does not execute

- Link: https://github.com/openminion/openminion/issues/909
- Category: bug · Priority: P1 · Needs info: no
- Rationale: forced_tools is advertised as a guarantee but a turn can end with zero tool calls, an ungrounded refusal, and a 'completed' status — silent incorrect behavior on the core tool-forcing contract.
- Draft reply:

  > This is the part I care most about: `forced_tools` is a contract, so a turn ending with `tool_calls: 0` and an ungrounded refusal should not be reported as `completed`. Two parts: (1) treat a forced tool that was never invoked as a failed turn, or retry once with the tool call templated, instead of silently completing; (2) make the `tool <name>` direct-request path deterministic rather than leaving the call to model choice. A 1.5B Q4 model will always be unreliable here, so please also reproduce against a mid-size model to confirm this is contract-level and not purely model capability.

### #913 — runtime: persist audit events and record kill-switch interventions

- Link: https://github.com/openminion/openminion/issues/913
- Category: feature · Priority: P1 · Needs info: no
- Rationale: The only AuditLog implementation is in-memory, so intervention, policy and credential-access events vanish on restart and kill-switch actions leave no audit record — a security and compliance gap, not just a nice-to-have.
- Draft reply:

  > Worth doing, and I'd treat durable audit as a correctness requirement rather than an enhancement: `InMemoryAuditLog` is the only implementation, so intervention, policy-decision and credential-access events disappear on restart. Suggest a file-backed append-only implementation (with rotation) behind the existing `AuditLog` interface, plus `AuditEvent` emission from `RuntimeManager.kill_switch` and `SafetyService.kill` so the kill switch is traceable after the fact. Please keep the event schema stable, since consumers will index these records.

### #922 — config: a profile whose `name` differs from its key fails the first Agent.run with "Unknown agent profile '<name>'"

- Link: https://github.com/openminion/openminion/issues/922
- Category: bug · Priority: P1 · Needs info: no
- Rationale: A valid-looking profile config constructs fine and then fails the first run with an error naming a profile that isn't in the config, so the misdirection blocks and confuses any multi-profile setup.
- Draft reply:

  > Thanks for the precise repro. The real defect is that a `name`/key mismatch passes validation at config load and only explodes when the run path resolves the profile, with an error naming a profile id that isn't in the config — so the message actively misdirects. Two fixes are acceptable: reject the mismatch at config load with a clear error, or resolve by key and treat `name` as display-only. Either way, please add a regression test with `name` != key and make sure the run path never resolves a profile by display name. Meanwhile the workaround for users is to keep `name` identical to its key.

### #910 — approvals: persist pending approval requests and add a restart-safe pending list

- Link: https://github.com/openminion/openminion/issues/910
- Category: feature · Priority: P2 · Needs info: no
- Rationale: Losing a live approval on restart leaves turns unresolvable and leaves no audit record, but it needs a schema and API surface rather than a quick patch.
- Draft reply:

  > Agreed — approvals that live only in `TurnHandle._pending_approval` are lost on restart, which is both an operator and an audit problem. Proposed shape: persist each request with id, turn/session id, tool, arguments digest, created_at and expiry; add `GET /approvals/pending` and a resolve path that works from storage instead of requiring the exact live handle; keep re-polling idempotent on resume. Please include the expiry/reaping policy and say what happens to handles that are in flight during an upgrade.

### #912 — The provider config cannot add a request header, so a provider that requires one refuses every turn

- Link: https://github.com/openminion/openminion/issues/912
- Category: feature · Priority: P2 · Needs info: no
- Rationale: Adapters hard-code their header dicts, so providers needing a custom header are unusable with the SDK; a config-level header extension is a contained feature, not a regression.
- Draft reply:

  > Reasonable request, and config is the right layer for it: add an optional `headers` map to the provider config, define precedence against the adapter's built-in keys (`Authorization`, `Content-Type`, `Accept`), and have every adapter merge it onto its literal dict rather than special-casing OpenAI. Please add a test with a header-requiring fake provider that fails without the header and passes with it, and document the reserved keys.

### #915 — memory: add a manual memctl consolidate command over the existing cycle

- Link: https://github.com/openminion/openminion/issues/915
- Category: feature · Priority: P2 · Needs info: no
- Rationale: Operational convenience over an already-implemented cycle: no correctness or safety impact, but valuable for debugging consolidation eligibility and forcing runs on demand.
- Draft reply:

  > The cycle is already factored in `run_consolidation_cycle`, so this is mostly wiring: add `memctl consolidate` with `--session/--agent/--scope`, a `--force` flag to bypass eligibility, `--dry-run`, and `--json` output that surfaces the eligibility/no-candidate reason. Please call the existing cycle rather than reimplementing candidate selection, and cover the no-candidate and forced paths in tests so the CLI output stays honest.

### #917 — [0.1.24] CortensorProvider ignores config tool_call_strategy in completion prompt, crashes on non-positive empty_result_max_attempts, and skips EMPTY_PAYLOAD exhaustion diagnostics

- Link: https://github.com/openminion/openminion/issues/917
- Category: bug · Priority: P2 · Needs info: no
- Rationale: Three distinct CortensorProvider defects (dropped tool_call_strategy, crash on non-positive empty_result_max_attempts, missing exhaustion diagnostics) limited to one provider, with a contributor already on it.
- Draft reply:

  > Thanks for the detail — please split this into three fixes if practical, since each has its own test surface: (1) pass `config["tool_call_strategy"]` through `_complete_via_completion_mode` instead of discarding it, (2) validate `empty_result_max_attempts` at config load and reject non-positive values with a clear error instead of crashing mid-turn, (3) emit the EMPTY_PAYLOAD exhaustion diagnostic on the completion path the way the other adapters do. Cross-adapter tests for all three would keep the Cortensor path from drifting again.

### #918 — [0.1.24] Agent.__init__ accepts duplicate decorated @tool functions and @tool/Handoff name collisions, crashing later at Agent.run()

- Link: https://github.com/openminion/openminion/issues/918
- Category: bug · Priority: P2 · Needs info: no
- Rationale: Validation only covers handoff uniqueness, so duplicate @tool entries and @tool/Handoff collisions survive __init__ and crash later at Agent.run(); easy to work around but a clear fail-fast gap.
- Draft reply:

  > Both gaps are real: `_validate_unique_resolved_names(self.handoffs)` covers handoffs only, so duplicate `@tool` objects and `@tool`/`Handoff` name collisions get past `__init__` and blow up at `Agent.run()`. Please extend the validation to the resolved tool set — dedupe identical tool objects and fail fast on any collision with both offending names in the message. This adds validation users may currently be relying on skipping, so note it in the CHANGELOG and cover a composed tool list and a tool/handoff collision in tests.
