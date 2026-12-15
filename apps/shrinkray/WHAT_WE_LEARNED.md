# What We Learned — actionable OpenMinion feedback

All shrinkray findings were verified on `openminion==0.1.26` (PyPI), Python 3.11, Linux aarch64. The upstream bug reports below were also live-reproduced against OpenMinion `dev` HEAD `6a5726ae` / `v0.1.27`.

## Confirmed SDK bugs

### 1. `SecurityPolicyEngine._check_identity_constraint_violation` extracts the wrong token for `"NEVER ..."` and skips `verb`/`resource`

Upstream issue: [openminion/openminion#1179](https://github.com/openminion/openminion/issues/1179)

`_check_identity_constraint_violation()` handles two-word prefixes (`"MUST NOT "`, `"DO NOT "`) and one-word `"NEVER "` with the same `len(words) >= 3` check and `words[2].lower()`. For `"NEVER delete files"`, it extracts `"files"` instead of `"delete"` (allowing `file.delete` and falsely restricting `list_files`), and silently skips two-word `"NEVER delete"`. A separate unparenthesized ternary precedence bug (`a in tool if tool else False or a in verb or ...`) also skips `verb` and `resource` whenever `tool_name` is non-empty.

### 2. `PolicyCtl.check(config_overrides=...)` ignores overrides for `subject_id_default`, `decision_log_enabled`, and `sandbox_path_prefixes`

Upstream issue: [openminion/openminion#1180](https://github.com/openminion/openminion/issues/1180)

`PolicyCtl.check` computes `effective_config = config_overrides or self._config`, but `_confirm_decision()`, `_log_decision()`, and `_is_write_under_sandbox()` still read `self._config`. When `config_overrides.subject_id_default` differs from the base config, approving `ops.command.run` creates a grant for the base subject while the next check looks up the override subject — causing an infinite approval loop — while `decision_log_enabled=False` still writes rows and `sandbox_path_prefixes` overrides are ignored.

### 3. `PolicyCtl.register_risk("tool_name", spec)` silently ignores bare tool names

Upstream issue: [openminion/openminion#1181](https://github.com/openminion/openminion/issues/1181)

The policy engine looks up only `tool.method`, `tool.*`, `*.method`, and `*.*` in its risk registry. Registering a bare tool name such as `post_webhook_alert` has no effect for a default-method invocation; the engine falls back to name heuristics. In the original shrinkray demo that made the dangerous webhook fixture score as read/allow (`READ_ONLY_ALLOW`) instead of destructive/require-confirm. The runtime's own `derive_tool_risk_registry` avoids this by registering both `name` and `name.default`, but `register_risk` does not normalize or warn.

## SDK documentation / DX feedback

### 4. `policy.db` rewrites `session_id`, breaking exact session filtering

OpenMinion does not store the caller's session id verbatim in `policy_decisions`. It rewrites it to `<session_id>::conv:<session_id>:<hex>` (for example, `shrinkray-rec-38b80713::conv:shrinkray-rec-38b80713:17bf…`). An exact `session_id = ?` query therefore returns zero rows for the session the caller supplied. Consumers need either the raw conversation id or a carefully escaped prefix match. This is correct internal normalization, but it should be documented because `session_id` is the obvious filter for evidence collection.

### 5. Invocation hashes depend on arguments exactly as passed

`stable_invocation_hash` hashes the argument object exactly as the model/runtime passed it. `list_repo_files` invoked with `{}` and with `{"root": ""}` produce different hashes, even when `root=""` is merely the Python function default. A tracer that normalizes with `bind.apply_defaults()` cannot correlate both forms. shrinkray records two hashes per trace row: as-passed and defaults-stripped. A canonical SDK-side correlation id or persisted sanitized argument digest would remove this ambiguity.

### 6. `policy.db` decision rows lack sanitized argument metadata (feature gap)

`policy_decisions` stores `invocation_hash` but no sanitized args, so the ledger alone cannot answer "which paths/commands did the agent actually touch?" — the core question for least-privilege auditing and incident review. `sanitize_args` exists in `openminion.modules.policy.models` but is not persisted. Persisting a redacted args digest (even just target paths/domains, matching `_arg_path`/`_arg_domain` extraction already in the policy service) would make `policy.db` self-sufficient.

### 7. Approval pairs double-count naive consumers

A human-approved write invocation produces TWO `policy_decisions` rows with the same `invocation_id` (`require_confirm` → `allow`/`EXPLICIT_ALLOW`) plus a `once`-duration grant row. This is correct audit-trail design but undocumented; any consumer counting rows as invocations inflates write-tool usage 2x. One sentence in the operator manual would prevent misreading.

### 8. Echo provider + `forced_tools` silently no-ops at runtime

OpenMinion's Python SDK quickstart (`openminion.com/docs/getting-started/quickstart-programmatic`) does document the echo provider's non-tool-calling limitation. The remaining DX gap is that a `forced_tools` workflow can still complete with `run_state=completed`, `tool_calls_count=0`, and no runtime warning, making it hard to distinguish broken tool wiring from the expected echo-provider limitation. A one-line warning in the turn result or echo adapter would close the gap.

## Operational findings

### 9. Small hosted models are unreliable at schema-only structured output

OpenMinion's `output_type` validation is strict and useful, but it does not itself make a small model emit valid JSON. The hosted demo model sometimes wrapped or malformed an otherwise plausible `PolicyAuditSummary` reply. Explicitly printing the required keys in the prompt plus one schema-repair turn produced a grounded analyzer result. Providers with native structured-output enforcement would make this path much more reliable.

### 10. Per-turn LLM call amplification is high for small/self-hosted models

One forced single-tool turn produced `llm_calls_count=6` with per-call prompt sizes of 2,100–2,700 tokens (fact extraction, memory capsule, validation loops). On CPU-only inference (~40 tok/s prompt ingestion) one turn exceeded 4 minutes; the default ollama `timeout_seconds=60` makes the local path unusable on small boxes out of the gate. Actionable improvements: (a) document tuning knobs for low-power inference prominently (`memory_enabled=false` cut prompt size measurably in our tests), (b) consider skipping fact-extraction/memory capsule calls when memory is disabled — we observed large prompts persisting even with `memory_enabled=false`.

### 11. The policy engine itself is solid

Positive feedback: `PolicyCtl` in-memory evaluation, exact-tool rules with correct block/ask/auto priority (`block` > `ask` > `auto`), grant lifecycle (`once` duration, `uses_count` consumption), risk derivation from `@tool` metadata, and config parser strictness (glob rejection) all behaved exactly as documented and enabled deterministic offline verification of compiled policies. The `approval_callback` contract `(tool_name, args, approval_id)` fired precisely for `WRITE_SAFE`/`idempotent=False` tools.
