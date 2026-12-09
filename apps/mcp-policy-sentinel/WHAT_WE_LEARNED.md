# What We Learned — Actionable `openminion==0.1.25` SDK Findings

Every finding below was observed firsthand while building and running `mcp-policy-sentinel` on `openminion==0.1.25` (Python 3.14.3, macOS). Each includes exact reproduction behavior and a concrete SDK improvement proposal.

---

### 1. `OpenMinionConfig.from_dict()` defers empty `agents` validation until `APIRuntime.from_config()`
- **Repro:** Run `mcp-policy-sentinel probe-sdk` (calls `OpenMinionConfig.from_dict({"providers": {"active": "openai"}})` followed by `APIRuntime.from_config(...)`).
- **Observed:** `OpenMinionConfig.from_dict()` succeeds silently, then crashes deep inside plugin activation (`resolve_default_agent_id`) with `ConfigValidationError: OpenMinionConfig.agents is empty; no default agent is available. Post-CSC configs must populate the 'agents' catalog.`
- **Suggestion:** Validate required Post-CSC fields (or provide a clear `OpenMinionConfig.minimal(provider=..., model=...)` factory helper) directly inside `from_dict()` so builder misconfiguration fails fast at config-parse time.

### 2. `APIRuntime.from_config()` requires explicit `home_root` and `data_root` even when `OPENMINION_HOME` is set
- **Observed:** Calling `APIRuntime.from_config(config=cfg)` raises `TypeError: missing 2 required keyword-only arguments: 'home_root' and 'data_root'` even when `OPENMINION_HOME` is configured in the environment.
- **Suggestion:** Default `home_root` from `OPENMINION_HOME` (falling back to `~/.openminion`) and `data_root` to `home_root / "data"` when omitted.

### 3. Custom `@tool(idempotent=True, dangerous=False)` functions are still classified as `Risk: write` (`ENFORCE_SAFE_CONFIRM`)
- **Observed:** In our live smoke test (`ping_audit` decorated with `@tool(idempotent=True, dangerous=False)`), OpenMinion's default Action Policy paused the turn with `Risk: write | Reason: ENFORCE_SAFE_CONFIRM | Choices: allow_once, allow_session, deny` unless an `approval_callback` explicitly allow-listed the tool.
- **Suggestion:** Respect explicit `idempotent=True, dangerous=False` metadata (or introduce a `read_only=True` decorator flag) so safe inspection tools map to `Risk: read` by default while `dangerous=True` tools remain strictly confirmation-gated.

### 4. Policy-paused turns report `AgentRunResult.run_state == "completed"` with `stats["tool_calls"] == 0`
- **Observed:** When a turn pauses on `ENFORCE_SAFE_CONFIRM` with `approval_callback=None`, `result.run_state` still returns `"completed"` while `result.text` contains `"Policy confirmation required."` and `stats["tool_calls"] == 0`.
- **Suggestion:** Emit a distinct `run_state="awaiting_approval"` (plus a structured `pending_approval` field on `AgentRunResult`) so programmatic callers never need brittle substring checks on `result.text`.

### 5. Denied `Handoff` aborts the entire turn instead of returning a tool-denied observation
- **Observed:** In `docs/evidence/2026-12-10-deny-run.json`, `SentinelAuditor` successfully executed `scan_mcp_config` and `diff_hardened_config`, then attempted `handoff_patch_architect`. Because `handoff_patch_architect` was routed through `approval_callback` and denied, Turn 1 immediately terminated with `sentinel: Confirmation denied. The action was not run.`, discarding the auditor's findings from the two already-completed read-only tools.
- **Suggestion:** Distinguish handoff denial from full-turn abort—return a structured `"handoff_denied"` tool result back to the caller agent so it can gracefully summarize its completed read-only findings.

### 6. Custom `@tool(dangerous=True)` mutations trigger `[act] closure judgment unavailable` on OpenAI-compatible 70B models
- **Observed:** In `docs/evidence/2026-12-10-approve-run.json`, `PatchArchitect` ran `diff_hardened_config` and `write_hardened_config` (approved via `approval_callback`, `written: True`, hardened JSON written cleanly to disk with `0` tool errors). Yet OpenMinion's closure judge ended Turn 2 with:
  `patch_architect: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`
- **Impact & Corroboration:** This corroborates upstream issues `#1043` (custom mutating `@tool` evidence recognition) and `#1050` (closure judge parsing on non-OpenAI providers). Exposing custom `@tool` return payloads as valid mutation evidence—and surfacing the closure judge's raw parse failure reason in diagnostics—would make custom mutating tools reliable across OpenAI-compatible inference backends.
