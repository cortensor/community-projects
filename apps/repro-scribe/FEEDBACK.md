# Feedback for OpenMinion and Cortensor

From building and running Repro Scribe on `openminion==0.1.23` with Gemini (19 Nov) and Cortensor Portal (20 Nov 2026), and the
9-case benchmark on `openminion==0.1.27` (18 Dec 2026, [bench/RESULTS.md](https://github.com/swiftbotlabs/repro-scribe/blob/main/bench/RESULTS.md)).
Each item has a repro in [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) or `findings/`; Portal items carry gateway request ids.

## Bugs (with repros)
| # | Area | Finding | Status |
|---|---|---|---|
| F3 | OpenMinion identity | `Agent(instructions=...)` cut at the identity budget, silently (in our test after ~865 chars, 24 of 40 rules lost; re-checked on 0.1.27: still 24 of 40) | issue #811 assigned to us; fix PR #812 **merged** into dev (`0d08e96`, 27 Nov) |
| F2 | task context | a model that omits `objective` in `task_update` ends the run with a clarify question | #719 family |
| F4 | output_type | schema validated but never sent to the model; with tools the final text is a closure summary | #720 family |
| F6 | config | connection `base_url` override ignored by `Agent.run`; `providers.openai.base_url` used | new |
| F7 | Portal + hybrid tool calls | oss-20b reply `Respond(answer=Paris, freshness=Known)` returned as text | new |
| F10 | Portal | 502 for model-output validation errors ("function not advertised", "tool arguments do not match") | new, request ids listed (20 Nov and 18 Dec) |
| F12 | CLI | the inspect command `openminion status tools` on a fresh home starts `python -m openminion.daemon serve` (the `runtime.daemon_auto_start` default) and leaves it running after it exits, without saying so (0.1.27). Repro: `python bench/cases/status_tools_daemon.py` | not in the 464-issue snapshot (related: #1054); a design choice worth surfacing, not a crash; reported as #1289 |
| F13 | CLI logging | `openminion tasks list` prints ~67 INFO bootstrap lines on stderr on a fresh home (0.1.27). Repro: `python bench/cases/list_info_logs.py` | new variant, related to #882; cause and checked fix in WHAT_WE_LEARNED; reported as #1290 |
| F14 | OpenAI-compatible providers | on Gemini's OpenAI endpoint some turns end in `ProviderError: openai response returned an unsupported tool` or `EMPTY_PROVIDER_RESPONSE`; a retry in a fresh session usually passes | seen in 6 of 9 benchmark cases (counts in bench/RESULTS.md) |
| F15 | task context | a request over 12,000 characters is refused before the turn starts ("too long to start as a task ... only up to 12,000"), and the refusal comes back as the reply text, so with `output_type` it surfaces as a schema error | known: #804 (same limit, still open on 0.1.27, now with a clearer refusal text); Repro Scribe now budgets 11,500 |
| F11 | agent loop on Portal | the model closes turns without required tools (no environment capture, no search); a "required tool set" would help | complete live run, 24 request ids |

## Rough edges
- F5: 8 model requests for a one-tool turn, 39 for one Repro Scribe run; minutes per turn at Portal latency. A lean-turn switch would help.
- F8: `Handoff` needs an `approval_callback` (classed as a local write); without one the reply is a policy prompt.
- F9: `AgentRunResult.text` starts with `"<agent id>: "`.
- F1: a minimal turn sends ~10.8k tokens; Groq free tier answers 413.
- `openminion doctor --json` prints plain text when the config is missing (covered by #573).
- The `cortensor-portal` preset says "requests do not automatically retry": Repro Scribe's gateway (retry + reroute + circuit
  breaker + request-id ledger) is a reusable answer and could be an SDK option.

## What worked well
- One complete live Portal run (61 min, 19 requests): with retries and rerouting, the whole SDK pipeline does finish on Portal.
- `subagent()` lineage and tool allowlists are explicit and testable (`subagent_context.tool_allowlist`).
- `approval_callback` is simple and reliable: deny really stops the tool (probe `approval_deny`).
- `run_stream(on_delta=...)` gives useful phase and tool events with no extra setup.
- `MemoryBundle` export/save/load round-trips cleanly for app-level memory.
