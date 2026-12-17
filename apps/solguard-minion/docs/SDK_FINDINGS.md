# Building Blocks Tested, SDK Findings & Actionable Feedback

Environment tested:
- **SDK version:** `openminion==0.1.27`
- **Python / OS:** Python 3.14 on Windows 11 (PowerShell)
- **Model backends tested:** Cortensor Portal (`https://api.cortensor.app/v1`, `gemma4`), OpenRouter (`openai/gpt-4.1-mini`), and a deterministic local OpenAI-compatible simulator (`--local-sim`)

---

## 1. Building Blocks Tested

| OpenMinion Building Block | How SolGuard Uses It | What Worked | What Broke / Rough Edges |
|---|---|---|---|
| **Agent Execution Loop** | 3-step sequential tool pipeline (`audit_solana_token` -> `verify_and_render_report` -> gated `issue_jupiter_swap_link`) | Clean multi-turn orchestration on OpenRouter (`gpt-4.1-mini`) and `--local-sim`; deterministic handoff between tool outputs and final answer. | On Cortensor Portal (`gemma4`), internal prompt overhead and closure judging frequently stalled runs or triggered `ProviderError` after 150s+. |
| **Models & Providers (Portal / Gemma4 / OpenRouter)** | OpenAI-compatible provider config targeting Cortensor Portal (`gemma4`) and OpenRouter (`openai/gpt-4.1-mini`) | Config-driven switching between providers works cleanly without changing tool code. | Portal `gemma4` has a tight token ceiling (`max_tokens: 768`) and high latency under default OpenMinion prompts; stock runs took `173.46s` and sometimes returned 0 tool calls. |
| **Tools (`@tool`)** | 3 typed Python tools registered on the OpenMinion agent | Typed argument parsing, tool execution traces, and long string outputs (fact ledgers + markdown reports) worked reliably. | Stock SDK injects internal `task_update` tool schemas on every turn, competing with domain tools for context budget and confusing smaller models. |
| **Permissions & Policy Approval Gate** | `issue_jupiter_swap_link` requires explicit interactive operator confirmation (`[y/N]`) | Policy gate reliably paused execution, displayed tool name + exact arguments (`token_symbol`, `mint_address`, `guard_verdict`), executed on `y` (`BONK`), and cleanly halted with `Confirmation denied. The action was not run.` on `N` (`SOON`). | Worked smoothly once tool calls reached the execution phase. |
| **Sessions & SQLite Storage** | Named `--session` runs stored in `.openminion/state/openminion.db` | Isolated session tracking across `demo-bonk`, `demo-soon`, and `demo-sim` runs worked out of the box. | Fresh clones fail if code assumes `.openminion/agents.json` already exists; we added a fallback config builder in `solguard/runtime_profiles.py`. |
| **Diagnostics & Telemetry** | `python main.py diagnostics` backed by per-run JSONL telemetry | Clear side-by-side comparison of latency, tool call count, approval decisions, and numeric verifier results across providers. | No built-in one-command latency breakdown per internal SDK phase (entry vs freshness vs closure judge) in stock OpenMinion. |

---

## 2. Reproducible SDK & Portal Findings (What Broke)

To keep stock SDK behavior reproducible while letting builders test a working agent end-to-end, all workarounds live in a single optional module (`solguard/openminion_compat.py`) and can be disabled at any time with `--strict-sdk`.

### Finding 1: Internal `task_update` schema injection bloats single-pass CLI agents
- **Affected version:** `openminion==0.1.27`
- **Steps to reproduce:**
  1. Configure Cortensor Portal (`gemma4`, `max_tokens: 768`) in `.openminion/agents.json`.
  2. Run `python main.py audit JUP --fixture-data --strict-sdk --approval deny`.
- **Expected behavior:** Only the 3 registered application tools (`audit_solana_token`, `verify_and_render_report`, `issue_jupiter_swap_link`) are sent in the request payload unless task tracking is enabled.
- **Actual behavior:** OpenMinion injects internal `task_update` tool schemas on every turn, inflating prompt size and pushing smaller hosted models (`gemma4`) into slow turns (`173.46s`) or empty tool calls (`Tools: 0`).
- **Actionable suggestion:** Add a config flag (e.g. `runtime.enable_task_tools: false`) or disable `task_update` injection by default when no task store / multi-task workflow is configured.

### Finding 2: Hidden freshness LLM round-trip adds latency and burns quota
- **Affected version:** `openminion==0.1.27`
- **Steps to reproduce:**
  1. Run any single-turn audit with `--strict-sdk` against a high-latency endpoint like Cortensor Portal.
  2. Observe LLM calls before and after tool execution.
- **Expected behavior:** A 3-tool pipeline should only perform the minimum LLM turns needed to invoke tools and compose the final response.
- **Actual behavior:** OpenMinion triggers an extra internal freshness-check LLM call, roughly doubling wall-clock time on Portal and consuming extra inference quota even when tools already fetch fresh live API data.
- **Actionable suggestion:** Expose an opt-out flag (`runtime.freshness_check_enabled: false`) or skip freshness checks automatically for deterministic tool-backed workflows.

### Finding 3: `tool_choice` stays on `auto` during mandatory entry/verification turns
- **Affected version:** `openminion==0.1.27`
- **Steps to reproduce:**
  1. Run `python main.py audit JUP --fixture-data --strict-sdk --approval deny` against `gemma4`.
- **Expected behavior:** When `tool_selection.enforce_required_tool_call` is `true`, the SDK should steer the model to call the entry tool rather than replying with ungrounded prose.
- **Actual behavior:** Requests go out with `tool_choice="auto"`, allowing smaller models to skip `audit_solana_token` or `verify_and_render_report` and return direct text (`Tools: 0`).
- **Actionable suggestion:** Map `enforce_required_tool_call: true` to OpenAI-compatible `tool_choice: "required"` (or explicit function choice when a workflow step requires a specific tool) for providers that support it.

### Finding 4: Closure judge failures raise `ProviderError` after tools already succeeded
- **Affected version:** `openminion==0.1.27`
- **Steps to reproduce:**
  1. Run `python main.py audit JUP --fixture-data --strict-sdk --approval deny` against Cortensor Portal (`gemma4`).
- **Expected behavior:** Once the agent finishes tool execution and produces a verified artifact, the run should exit cleanly.
- **Actual behavior:** Post-run closure judging times out or fails to parse Portal responses, raising `ProviderError` after `158.48s` even though tool execution already completed.
- **Actionable suggestion:** Make the closure judge opt-in for CLI/tool-only agents and treat a closure-judge timeout as a non-fatal warning rather than failing the whole turn.

---

## 3. Portal & Gemma4 Evidence (`python main.py diagnostics`)

Measured runs logged during development (all secrets omitted):

| UTC Time | Mode | Token | Status | Latency | Tools | Approvals | Verifier |
|---|---|---|---|---|---|---|---|
| `2026-12-17T12:31:43+00:00` | `live(fixture)` (Portal `gemma4`, pre-shim) | `JUP` | `ok` | `173.46s` | `0` | - | - |
| `2026-12-17T12:48:35+00:00` | `live(fixture)` (Portal `gemma4`, compat shim) | `JUP` | `ok` | `53.88s` | `0` | - | - |
| `2026-12-17T12:56:53+00:00` | `live(fixture)` (Portal `gemma4`) | `JUP` | `ProviderError` | `158.48s` | `1` | - | - |
| `2026-12-17T18:04:49+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `BONK` | `ok` | `38.86s` | `3` | `issue_jupiter_swap_link:allow` | `15/15 (PASS)` |
| `2026-12-17T18:17:24+00:00` | `openrouter:openai/gpt-4.1-mini` (live API) | `SOON` | `ok` | `134.93s` | `2` | `issue_jupiter_swap_link:deny` | `19/19 (PASS)` |
| `2026-12-17T18:37:02+00:00` | `local-sim(fixture)` | `JUP` | `ok` | `2.90s` | `2` | `issue_jupiter_swap_link:deny` | `12/12 (PASS)` |

**Key takeaway on Portal + Gemma4:** Stripping unused `task_update` schemas and skipping the redundant freshness probe cut Portal turn latency from **173.46s down to 53.88s** (~3.2x speedup). However, reliable multi-step tool calling on `gemma4` still needs stricter `tool_choice` support and higher output headroom than `768` tokens for structured cited memos.

## 4. Reproducing Stock vs Shim vs Local-Sim

```bash
# 1. Zero-quota smoke test (works on a fresh clone, no API keys needed)
python main.py audit JUP --local-sim --fixture-data --swap-link --approval deny

# 2. Cortensor Portal with compat shim (default)
python main.py audit JUP --fixture-data --approval deny

# 3. Stock OpenMinion 0.1.27 behavior (reproduces findings 1-4)
python main.py audit JUP --fixture-data --strict-sdk --approval deny
```
