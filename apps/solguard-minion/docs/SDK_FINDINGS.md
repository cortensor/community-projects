# Building Blocks Tested, Telemetry Traces & SDK Findings

Environment tested:
- **SDK version:** `openminion==0.1.27`
- **Python / OS:** Python 3.14 on Windows 11 (PowerShell)
- **Model backends tested:** Cortensor Portal (`https://api.cortensor.app/v1`, `gemma4`), OpenRouter (`openai/gpt-4.1-mini`), and a deterministic local OpenAI-compatible simulator (`--local-sim`)

### Upstream Issues & Maintainer Triages (`openminion/openminion`)
- [#1277: Freshness entry fallback latency on `gemma4`](https://github.com/openminion/openminion/issues/1277) (triaged; redacted `telemetry.db` trace posted, brain/core hold noted)
- [#1278: Closure judge / `solguard-live-3` `ProviderError` trace](https://github.com/openminion/openminion/issues/1278) (triaged; fail-closed closure confirmed intentional, trace corrected `solguard-live-3` failure to `act` iteration 2 `EMPTY_PAYLOAD` at `completion_tokens=768`)
- [#1279: Entry `task_context` rejection & `enforce_required_tool_call` behavior](https://github.com/openminion/openminion/issues/1279) (triaged; redacted `telemetry.db` trace posted showing `brain.task_context.rejected` after `gemma4` emitted `audit_solana_token`)

---

## 1. Building Blocks Tested

| OpenMinion Building Block | How SolGuard Uses It | What Worked | What Broke / Rough Edges |
|---|---|---|---|
| **Agent Execution Loop** | 3-step sequential tool pipeline (`audit_solana_token` -> `verify_and_render_report` -> gated `issue_jupiter_swap_link`) | `2/2` live end-to-end runs succeeded on OpenRouter (`gpt-4.1-mini`), and deterministic runs passed on `--local-sim`. | `0/3` full pipeline completions on Cortensor Portal (`gemma4`): `solguard-live-1` stopped on `brain.task_context.rejected`, `solguard-live-2` returned text (`finish_reason="stop"`), and `solguard-live-3` failed in `act` iteration 2 with `EMPTY_PROVIDER_RESPONSE`. |
| **Models & Providers (Portal / Gemma4 / OpenRouter)** | OpenAI-compatible provider config targeting Cortensor Portal (`gemma4`) and OpenRouter (`openai/gpt-4.1-mini`) | Config-driven switching between providers works cleanly without changing tool code. | Portal `gemma4` hit high latency (`52s-104s` per call), failed to satisfy typed entry contracts, and returned `EMPTY_PAYLOAD` at `completion_tokens=768` during `act` iteration 2. |
| **Tools (`@tool`)** | 3 typed Python tools registered on the OpenMinion agent | Typed argument parsing, execution traces, and long string outputs (fact ledgers + markdown reports) worked reliably. | Small hosted models struggled with the combined entry `task_context` update contract + tool schema on Portal (`gemma4`). |
| **Permissions & Policy Approval Gate** | `issue_jupiter_swap_link` requires explicit interactive operator confirmation (`[y/N]`) | Policy gate paused execution, showed tool name and exact arguments (`token_symbol`, `mint_address`, `guard_verdict`), executed on `y` (`BONK`), and cleanly halted with `Confirmation denied. The action was not run.` on `N` (`SOON`). | Worked smoothly once tool calls reached execution. |
| **Sessions & SQLite Storage** | Named `--session` runs stored in `.openminion/state/openminion.db` | Isolated session tracking across `demo-bonk`, `demo-soon`, and `demo-sim` worked out of the box. | Fresh clones failed when code assumed `.openminion/agents.json` already existed; added a fallback config builder in `solguard/runtime_profiles.py`. |
| **Diagnostics & Telemetry** | `python main.py diagnostics` + OpenMinion's `telemetry.db` | OpenMinion's `telemetry.db` (`chat.phase_timing`, `llm.call.completed`, `brain.*`) captured exact phase latencies and root causes. | Minor telemetry mismatch observed in `solguard-live-1`: `chat.phase_timing.provider_calls_total` logged `1` (`["entry"]`) while `provider_attempts` logged both `entry` and `freshness_classify`. |

---

## 2. Exact Portal & Gemma4 Findings (Grounded in `telemetry.db`)

All findings below are grounded in existing redacted `telemetry.db` traces from our three logged Portal (`gemma4`) sessions (`solguard-live-1`, `solguard-live-2`, `solguard-live-3`). Passing `--strict-sdk` disables `solguard/openminion_compat.py` to reproduce stock `0.1.27` behavior.

### Finding 1: Freshness fallback triggered by missing typed contract on `gemma4` ([openminion#1277](https://github.com/openminion/openminion/issues/1277))
- **Stock behavior verified with maintainers:** `openminion==0.1.27` does not unconditionally make a second LLM call for freshness; a valid typed entry freshness contract returns in one model call.
- **What happened on Portal `gemma4` (`solguard-live-1`, `run_id=dcb195be2ad0495bbf0a8df8047c94fb`):**
  - `entry` call (`llm_call_id=3e201104-7da4-4317-bf22-f67b47dc095c`): `103.92s` (`2513` input / `342` output tokens, `finish_reason="tool_calls"`).
  - `brain.freshness.entry_fallback` fired with `reason="missing_or_invalid_contract"`.
  - Fallback `freshness_classify` call took `67.95s` and ended with `outcome="error"`, `error_code="PROVIDER_ERROR"` (`classifier_mode="classifier_failed"`).
- **Latency attribution (`172.45s` vs `52.69s` in `telemetry.db`; `173.46s` vs `53.88s` wrapper wall-clock):** The full difference cannot be attributed to freshness alone. In `solguard-live-2` (compat shim active), `entry` took `52.39s` (`tool_schema_bytes=353`, `finish_reason="stop"`) and the local freshness bypass returned in `<10ms`. So `67.95s` came from skipping the failed freshness fallback, while `~51.5s` came from Portal `entry` latency variance and smaller prompt/schema size.
- **Minor telemetry observation:** In `solguard-live-1`, `chat.phase_timing.provider_calls_total` recorded `1` (`provider_call_purposes=["entry"]`) even though `provider_attempts` recorded both `entry` and `freshness_classify`.

### Finding 2: `brain.task_context.rejected` halted a valid `entry` tool call on `gemma4` ([openminion#1279](https://github.com/openminion/openminion/issues/1279))
- **Trace (`solguard-live-1`):** `forced_tools_count=1`, `entry_tool_spec_count=1`, `tool_schema_bytes=1746`.
- **Actual sequence:** `gemma4` did emit `audit_solana_token` on `entry` (`finish_reason="tool_calls"`, `brain.entry.path_detected={"tool_call_names": ["audit_solana_token"]}`). Immediately afterward, `brain.task_context.rejected` fired with `reason="invalid_or_missing_update"`, routing `brain.entry` to `route="respond"` (`reason_code="invalid_task_context_update"`) and asking the user to restate task conditions. Because of this rejection, `tool_calls_ms` remained `0`.
- **Maintainer clarification:** Task-context validation is part of the brain's state contract, and `enforce_required_tool_call` is scoped to the service's required-tool lane rather than forcing provider `tool_choice="required"` on every brain call.

### Finding 3: `solguard-live-3` failed in `act` iteration 2 at `completion_tokens=768`, not closure judging ([openminion#1278](https://github.com/openminion/openminion/issues/1278))
- **Trace (`solguard-live-3`, `run_id=d48d8ad4b8f1418e90ce752d9ee8c700`):**
  - `entry` (`55.81s`, `finish_reason="tool_calls"`): picked `audit_solana_token` and routed to `act_loop_adaptive`.
  - Iteration 1: `audit_solana_token` (`call_cymlu4ey`) succeeded in `15ms`.
  - Iteration 2 (`act`, `101.39s`): `gemma4` consumed `prompt_tokens=3532` and hit `completion_tokens=768` (`max_tokens=768`), returning `error_code="EMPTY_PAYLOAD"` -> final SDK error `EMPTY_PROVIDER_RESPONSE` (`ProviderError`). No closure-judge event was emitted.
- **Maintainer clarification:** Even when closure judging is reached, fail-closed `act_closure_unverified` is intentional in `v0.1.27`. Our initial issue report misattributed this `ProviderError` to closure judging, and we posted the corrected trace on `#1278`.

---

## 3. Measured Runs (`python main.py diagnostics` + `telemetry.db`)

| UTC Time | Session / Mode | Token | Status | Wall Latency | Tools Executed | Approvals | Verifier |
|---|---|---|---|---|---|---|---|
| `2026-12-17T12:31:43+00:00` | `solguard-live-1` (Portal `gemma4`, stock) | `JUP` | `ok` (clarify via `invalid_task_context_update`) | `173.46s` (`172.45s` SDK) | `0` (`entry` called tool, rejected) | - | - |
| `2026-12-17T12:48:35+00:00` | `solguard-live-2` (Portal `gemma4`, compat shim) | `JUP` | `ok` (`entry_text_response`) | `53.88s` (`52.69s` SDK) | `0` | - | - |
| `2026-12-17T12:56:53+00:00` | `solguard-live-3` (Portal `gemma4`, compat shim) | `JUP` | `ProviderError` (`EMPTY_PROVIDER_RESPONSE` at `768` tokens) | `158.48s` (`157.59s` SDK) | `1` (`audit_solana_token`) | - | - |
| `2026-12-17T18:04:49+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `BONK` | `ok` | `38.86s` | `3` | `issue_jupiter_swap_link:allow` | `15/15 (PASS)` |
| `2026-12-17T18:17:24+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `SOON` | `ok` | `134.93s` | `2` | `issue_jupiter_swap_link:deny` | `19/19 (PASS)` |
| `2026-12-17T18:37:02+00:00` | `local-sim(fixture)` | `JUP` | `ok` | `2.90s` | `2` | `issue_jupiter_swap_link:deny` | `12/12 (PASS)` |

**Key takeaway for Portal + Gemma4 builders:**
- **Portal completion rate:** `0/3` full 3-tool pipeline completions on `gemma4` (`1/3` reached tool execution before hitting `EMPTY_PAYLOAD` at the `768`-token output cap in `act` iteration 2).
- **Practical takeaway:** Multi-step grounded tool agents need either higher completion headroom than `768` tokens on Portal `gemma4` or a model that consistently satisfies OpenMinion's typed entry freshness and task-context contracts (as `openai/gpt-4.1-mini` did on `2/2` live Solana runs).

## 4. Reproducing Stock vs Shim vs Local-Sim

```bash
# 1. Zero-quota smoke test (works on a fresh clone, no API keys needed)
python main.py audit JUP --local-sim --fixture-data --swap-link --approval deny

# 2. Cortensor Portal with compat shim (default)
python main.py audit JUP --fixture-data --approval deny

# 3. Stock OpenMinion 0.1.27 behavior
python main.py audit JUP --fixture-data --strict-sdk --approval deny
```
