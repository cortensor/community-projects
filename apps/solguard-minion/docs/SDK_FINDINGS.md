# Building Blocks Tested, SDK Findings & Actionable Feedback

Environment tested:
- **SDK version:** `openminion==0.1.27`
- **Python / OS:** Python 3.14 on Windows 11 (PowerShell)
- **Model backends tested:** Cortensor Portal (`https://api.cortensor.app/v1`, `gemma4`), OpenRouter (`openai/gpt-4.1-mini`), and a deterministic local OpenAI-compatible simulator (`--local-sim`)

### Filed Upstream Issues (`openminion/openminion`)
- [#1277 ? Add config opt-out to skip `classify_request_freshness` LLM round-trip](https://github.com/openminion/openminion/issues/1277)
- [#1278 ? Make `_evaluate_closure_or_unverified` timeout/failure non-fatal (or opt-out) when tools already succeeded](https://github.com/openminion/openminion/issues/1278)
- [#1279 ? Allow disabling entry `TASK_UPDATE_FIELD` schema injection and honor `enforce_required_tool_call` via `tool_choice`](https://github.com/openminion/openminion/issues/1279)

---

## 1. Building Blocks Tested

| OpenMinion Building Block | How SolGuard Uses It | What Worked | What Broke / Rough Edges |
|---|---|---|---|
| **Agent Execution Loop** | 3-step sequential tool pipeline (`audit_solana_token` -> `verify_and_render_report` -> gated `issue_jupiter_swap_link`) | `2/2` live end-to-end runs succeeded on OpenRouter (`gpt-4.1-mini`), and deterministic runs passed on `--local-sim`. | `0/3` full pipeline completions on Cortensor Portal (`gemma4`): `2/3` returned single-turn responses with `Tools: 0`, and `1/3` exited with `ProviderError` after `1` tool call (`158.48s`). |
| **Models & Providers (Portal / Gemma4 / OpenRouter)** | OpenAI-compatible provider config targeting Cortensor Portal (`gemma4`) and OpenRouter (`openai/gpt-4.1-mini`) | Config-driven switching between providers works cleanly without changing tool code. | Portal `gemma4` has a tight token ceiling (`max_tokens: 768`) and high latency under default OpenMinion prompts; stock single-turn runs took `173.46s`. |
| **Tools (`@tool`)** | 3 typed Python tools registered on the OpenMinion agent | Typed argument parsing, tool execution traces, and long string outputs (fact ledgers + markdown reports) worked reliably. | Stock SDK injects internal `TASK_UPDATE_FIELD` tool schemas on every turn ([#1279](https://github.com/openminion/openminion/issues/1279)), competing with domain tools for context budget. |
| **Permissions & Policy Approval Gate** | `issue_jupiter_swap_link` requires explicit interactive operator confirmation (`[y/N]`) | Policy gate reliably paused execution, displayed tool name + exact arguments (`token_symbol`, `mint_address`, `guard_verdict`), executed on `y` (`BONK`), and cleanly halted with `Confirmation denied. The action was not run.` on `N` (`SOON`). | Worked smoothly once tool calls reached the execution phase. |
| **Sessions & SQLite Storage** | Named `--session` runs stored in `.openminion/state/openminion.db` | Isolated session tracking across `demo-bonk`, `demo-soon`, and `demo-sim` runs worked out of the box. | Fresh clones fail if code assumes `.openminion/agents.json` already exists; we added a fallback config builder in `solguard/runtime_profiles.py`. |
| **Diagnostics & Telemetry** | `python main.py diagnostics` backed by per-run JSONL telemetry | Clear side-by-side comparison of latency, tool call count, approval decisions, and numeric verifier results across providers. | No built-in one-command latency breakdown per internal SDK phase (entry vs freshness vs closure judge) in stock OpenMinion. |

---

## 2. Reproducible SDK & Portal Findings (What Broke)

To keep stock SDK behavior reproducible while letting builders test a working agent end-to-end, all workarounds live in a single optional module (`solguard/openminion_compat.py`) and can be disabled at any time with `--strict-sdk`.

### Finding 1: Internal `TASK_UPDATE_FIELD` schema injection bloats single-pass CLI agents ([openminion#1279](https://github.com/openminion/openminion/issues/1279))
- **Affected version:** `openminion==0.1.27`
- **Hooked symbols:** `openminion.modules.brain.loop.context.task_entry` (`prepare_task_context_prompt`, `entry_task_tool_specs`) and `apply_entry_task_context`
- **Steps to reproduce:**
  1. Configure Cortensor Portal (`gemma4`, `max_tokens: 768`) in `.openminion/agents.json`.
  2. Run `python main.py audit JUP --fixture-data --strict-sdk --approval deny`.
- **Expected behavior:** Only the 3 registered application tools (`audit_solana_token`, `verify_and_render_report`, `issue_jupiter_swap_link`) are sent unless task tracking is enabled.
- **Actual behavior:** OpenMinion injects internal task-context prompts and `TASK_UPDATE_FIELD` schemas on every turn, inflating prompt size and pushing smaller hosted models (`gemma4`) into slow turns (`173.46s`) or empty tool calls (`Tools: 0`).
- **Actionable suggestion:** Add a config flag (e.g. `runtime.task_context_enabled: false`) to disable internal task schema injection on single-pass CLI agents.

### Finding 2: Hidden freshness LLM round-trip adds latency and burns quota ([openminion#1277](https://github.com/openminion/openminion/issues/1277))
- **Affected version:** `openminion==0.1.27`
- **Hooked symbol:** `openminion.modules.brain.loop.orchestration.classify_request_freshness`
- **Steps to reproduce:**
  1. Run any single-turn audit with `--strict-sdk` against a high-latency endpoint like Cortensor Portal.
  2. Observe LLM calls before tool execution begins.
- **Expected behavior:** Tool-backed CLI agents that already fetch live external API data should be able to opt out of the extra freshness classifier round-trip.
- **Actual behavior:** Stock `0.1.27` always invokes `classify_request_freshness` over the model backend, adding latency and inference quota burn on every turn.
- **Actionable suggestion:** Expose `runtime.freshness_check_enabled: false` to return a local `FreshnessContract` without an extra LLM round-trip.

### Finding 3: `tool_choice` stays on `auto` during mandatory entry/verification turns ([openminion#1279](https://github.com/openminion/openminion/issues/1279))
- **Affected version:** `openminion==0.1.27`
- **Hooked symbol:** `openminion.modules.brain.loop.tools.runtime.DefaultAdaptiveToolLoopLLMRuntime.complete`
- **Steps to reproduce:**
  1. Set `runtime.tool_selection.enforce_required_tool_call: true` and run `python main.py audit JUP --fixture-data --strict-sdk --approval deny` against `gemma4`.
- **Expected behavior:** When `enforce_required_tool_call` is `true`, the SDK should pass `tool_choice: "required"` (falling back to `"auto"` only if the provider rejects it).
- **Actual behavior:** Requests go out with `tool_choice="auto"`, allowing smaller models to skip `audit_solana_token` and reply with direct prose (`Tools: 0`).
- **Actionable suggestion:** Map `enforce_required_tool_call: true` to `tool_choice: "required"` with clean provider-rejection fallback.

### Finding 4: Closure judge failures raise `ProviderError` after tools already succeeded ([openminion#1278](https://github.com/openminion/openminion/issues/1278))
- **Affected version:** `openminion==0.1.27`
- **Hooked symbol:** `openminion.modules.brain.loop.adaptive.finalization._evaluate_closure_or_unverified`
- **Steps to reproduce:**
  1. Run `python main.py audit JUP --fixture-data --strict-sdk --approval deny` against Cortensor Portal (`gemma4`).
- **Expected behavior:** Once tools succeed and `action_result` contains a valid output, a closure judge timeout should warn and close gracefully rather than aborting the run.
- **Actual behavior:** `_evaluate_closure_or_unverified` returns `_ClosureFailure` and raises `ProviderError` after `158.48s` (`Tools: 1`).
- **Actionable suggestion:** Add `runtime.closure_judge_enabled: false` / `closure_judge_fail_open: true` so completed tool outputs are not discarded on timeout.

---

## 3. Portal & Gemma4 Evidence (`python main.py diagnostics`)

Measured runs logged during development (all secrets omitted):

| UTC Time | Mode | Token | Status | Latency | Tools | Approvals | Verifier |
|---|---|---|---|---|---|---|---|
| `2026-12-17T12:31:43+00:00` | `live(fixture)` (Portal `gemma4`, pre-shim) | `JUP` | `ok` (no tools called) | `173.46s` | `0` | - | - |
| `2026-12-17T12:48:35+00:00` | `live(fixture)` (Portal `gemma4`, with `openminion_compat.py`) | `JUP` | `ok` (no tools called) | `53.88s` | `0` | - | - |
| `2026-12-17T12:56:53+00:00` | `live(fixture)` (Portal `gemma4`) | `JUP` | `ProviderError` | `158.48s` | `1` | - | - |
| `2026-12-17T18:04:49+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `BONK` | `ok` | `38.86s` | `3` | `issue_jupiter_swap_link:allow` | `15/15 (PASS)` |
| `2026-12-17T18:17:24+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `SOON` | `ok` | `134.93s` | `2` | `issue_jupiter_swap_link:deny` | `19/19 (PASS)` |
| `2026-12-17T18:37:02+00:00` | `local-sim(fixture)` | `JUP` | `ok` | `2.90s` | `2` | `issue_jupiter_swap_link:deny` | `12/12 (PASS)` |

**Honest Portal + Gemma4 Summary:**
- **Completion rate on Portal (`gemma4`):** `0/3` full 3-tool pipeline completions (`2/3` returned single-turn HTTP 200 responses with `0` tool calls; `1/3` executed `1` tool then failed with `ProviderError`).
- **Latency impact of the compat shim:** Applying `solguard/openminion_compat.py` on Portal (`gemma4`) reduced single-turn latency from **173.46s down to 53.88s** (~3.2x faster). This improvement comes from our local compat layer skipping `classify_request_freshness` and trimming task prompts rather than a stock SDK change, and both single-turn Portal runs still returned `Tools: 0`.
- **Live end-to-end completion:** On OpenRouter (`openai/gpt-4.1-mini`), the exact same OpenMinion `0.1.27` agent completed `2/2` live Solana audits end-to-end (`BONK` `ALLOW`, `SOON` `BLOCK`) with `100%` numeric grounding (`15/15` and `19/19`).

## 4. Reproducing Stock vs Shim vs Local-Sim

```bash
# 1. Zero-quota smoke test (works on a fresh clone, no API keys needed)
python main.py audit JUP --local-sim --fixture-data --swap-link --approval deny

# 2. Cortensor Portal with compat shim (default)
python main.py audit JUP --fixture-data --approval deny

# 3. Stock OpenMinion 0.1.27 behavior (reproduces issues #1277, #1278, #1279)
python main.py audit JUP --fixture-data --strict-sdk --approval deny
```
