# What We Learned — Actionable Feedback for OpenMinion & Cortensor

Building **SolAuditMinion** end-to-end on `openminion==0.1.24` (and auditing `openminion/openminion` `dev`) gave us six concrete, actionable recommendations — two of which are already backed by acknowledged upstream Issues (`#917`, `#918`) and merge-ready PRs (`#920`, `#919`), plus one private security advisory (`GHSA-jm47-pq7f-v8f9`).

---

## 1. Keep `CortensorProvider` Prompt Strategy and Parser Strategy Strictly in Sync

PR `#862` fixed `_parse_response_payload()` in `CortensorProvider` to honor `config["tool_call_strategy"]`, but `_complete_via_completion_mode()` still contains `del tool_call_strategy` (line 292) and `_build_completion_prompt()` reads `request.metadata.get("tool_call_strategy", "hybrid")` instead. As a result, `"tool_call_strategy": "native"` injects a fallback JSON tool-call contract into the completion prompt while refusing to parse fallback JSON tool calls from the reply.

Similarly, `empty_result_max_attempts` should use `self._resolve_positive_int(...)` (just like `result_wait_attempts` and `session_retry_rounds`) instead of raw `_as_int(...)`, and `openai_chat` exhaustion should `break` into the existing `trace_id`/`attempts` diagnostic block instead of re-raising early and leaving lines 185–196 unreachable.

- **Upstream Issue & Fix PR:** Issue [#917](https://github.com/openminion/openminion/issues/917) (assigned to `@ngominhtam1998` by `@wireindevice`) → PR [#920](https://github.com/openminion/openminion/pull/920) (**`150 passed + 36 subtests`**, `CortensorProvider.complete` ratcheted `169 → 153` LOC).

---

## 2. Fail Fast in `Agent.__init__` on Tool & Handoff Name Collisions

OpenMinion already validates duplicate `Handoff` names early in `Agent.__init__` via `_validate_unique_resolved_names(self.handoffs)`, giving builders an immediate `ValueError`. Extending the exact same fail-fast check to:
1. Deduplicate identical `@tool` function objects (common when composing `COMMON_TOOLS + SPECIALIST_TOOLS` lists) instead of appending duplicate builders to `_tool_family_builders`,
2. Reject distinct `@tool` functions sharing the same `name`, and
3. Reject `Handoff` resolved names colliding with decorated `@tool` names

eliminates confusing late `ToolRuntimeError: Tool already registered` crashes during `Agent.run()`.

- **Upstream Issue & Fix PR:** Issue [#918](https://github.com/openminion/openminion/issues/918) (assigned to `@ngominhtam1998` by `@wireindevice`) → PR [#919](https://github.com/openminion/openminion/pull/919) (**`129 passed`**).

---

## 3. Provide a Lean-Turn Mode for Local-Code Agents on Rate-Limited Endpoints

Even with `auto_fact_extraction: false`, OpenMinion `0.1.24` executes multiple internal LLM calls per `Agent.run()` turn (freshness check, task-context preflight, closure judge), burning ~4–6 requests per turn. On free-tier endpoints (e.g., OpenRouter's `50`-req/day free cap) or high-latency Cortensor Portal sessions, offering a first-class `lean_turn: true` flag for pure local-tool workflows would cut latency and request volume by 3–5×.

---

## 4. Design Tool Contracts for Small Arguments + Grounded State

During live runs on free OpenRouter endpoints, passing full 5–6 KB Markdown reports and Solidity test skeletons through `write_audit_artifacts` caused two real issues:
1. High output-token cost and occasional JSON truncation at OpenRouter's `max_tokens=2048` default.
2. OpenMinion's task-context preflight (`#895`) occasionally rejected multi-line Markdown prompts with `"I could not safely update the task conditions."`

**Pattern that worked cleanly:** Have the LLM pass compact identifiers (`report_filename`, `invariant_filename`) while the write tool renders from the grounded `AuditVerdict` held in `ToolWorkspaceState` (still strictly gated by OpenMinion's `action_policy` + `SolAuditApprovalGate`). This reduced write-stage token usage by ~10× and made `DENY` / `ALLOW_ONCE` / single-use replay rejection rock-solid in live OpenRouter runs (`examples/live_openrouter/run1_v1/cortensorstakingvault_v1_receipt.json`).

---

## 5. Free-Tier, Gemma 4 & Reasoning-Model Live Testing Observations

We tested multiple `$0` OpenRouter models directly through OpenMinion `0.1.24`:
- **`nvidia/nemotron-3.5-lightning:free`:** Executed our fresh live `run1_v1` receipt (`examples/live_openrouter/run1_v1/cortensorstakingvault_v1_receipt.json`) with `HTTP 200`, completing Stage 1 Coordinator (`inspect_solidity_contract`), Stage 3 Grounding Guard (`PASS`, `7` verified / `0` rejected), Stage 4 `DENY` + `ALLOW_ONCE` + single-use replay rejection (real OpenRouter tool-call IDs `call-f4b606a4-...`, `call-d1f8354b-...`, `call-70490938-...`), Stage 5 `submit_turn()` streaming (`12` `TurnChunk` events including `final_text`), and Stage 6 `MemoryBundle` export.
- **`nvidia/nemotron-3-ultra-550b-a55b:free`:** Completed Stage 1 Coordinator (`888` chars) and Stage 2 Specialist `subagent()` (`4,956`-char Pydantic `AuditVerdict`, `7` verified findings, `0` rejected, actionable EIP-1271 & `SafeERC20` remediation advice) before heavy reasoning latency hit per-turn timeouts on downstream stages.
- **`google/gemma-4-31b-it:free` & `google/gemma-4-26b-a4b-it:free`:** Listed as tool-capable (`262k` context) on OpenRouter, but upstream free pools returned `HTTP 429 (temporarily rate-limited upstream)`. OpenMinion cleanly surfaced `ProviderError(RATE_LIMITED)`.
- **`particle-ai/particle-1:free`:** Initially completed live tool calls and strong economic-risk audits, then returned `HTTP 404` when moved to paid-only (`particle-ai/particle-1`) by the upstream provider.
- **Takeaway for OpenMinion & Cortensor builders:** Reasoning models on free endpoints need generous per-stage turn timeouts (`>=180s`) AND a `lean_turn` mode so a single 6-stage audit does not burn ~25–30 of a 50-request/day free budget on internal preflight/closure turns.

---

## 6. `openminion doctor` Is Genuinely Useful — Make Flag Order & Paths Even Friendlier

Running `openminion --config <path> doctor` immediately caught that our first draft wrote an inline `api_key` into `agents.json` (`WARN security.secrets.redaction_posture`), prompting us to switch cleanly to `api_key_env` (`ok=20 warn=6 fail=0, critical=0`). Two small DX wins for the CLI:
1. Accept `openminion doctor --config <path>` in addition to `openminion --config <path> doctor`.
2. Resolve relative `storage.path` values relative to the `agents.json` file (or warn when `storage.path` repeats `data_root`) to avoid double-prefixed SQLite paths like `runs/state/runs/state/state/openminion.db`.
