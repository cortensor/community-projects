# Building Blocks Tested

OpenMinion 0.1.26 (PyPI), Dec 14 2026. Local runs: Ollama 0.22.1 with `llama3.1:8b` on an Apple
silicon Mac (24 GB). Every agent run left a receipt in `.starter/receipts.jsonl`; the numbers below
come from those receipts and from [BUILD_LOG.md](BUILD_LOG.md). The run in the video is in
[runs/2026-12-16-take3](runs/2026-12-16-take3/) with its receipt.

| Building block | How the starter uses it | Result |
|---|---|---|
| `Agent` | Up to two agents per `starter explain`, each with one tool: a check agent, then a draft agent only when nothing matched; `agent_id` picks the profile (`offline`, `local`, `portal`, `router`) | Works on echo and Ollama |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `read_issue`, `search_known_issues` run without a prompt | Works |
| `@tool` with the default scope + `approval_callback` | `save_report_draft` asks the developer first; a decline writes nothing | Works. A declined run's reply is the runtime's own "Confirmation denied. The action was not run.", so the starter detects it and says so plainly. Once, OpenMinion asked us to approve a call that had no arguments at all, so the tool refuses empty drafts. A body the model wrote as JSON arrived decoded and was saved as a printed dict (#1087, `repro_9`), so the tool turns either shape into markdown |
| Tool results (observed) | `read_issue` returns an issue to the model | Each string reaches the model cut at 1,200 characters (#790, `repro_8`), which hid #603's results table and led to a failing workaround. `read_issue` now returns short fields: the opening, the quoted error lines, and the lines on what works or fails |
| `Agent.run_stream(on_delta=...)` | Live progress lines while the model works (`PhaseStatus.label`, `tool_started`, `tool_completed`); the `error` status key marks a failed turn | Works |
| `AgentRunResult.stats` and `.metadata` | Receipts: model calls by purpose, tokens, duration, run and request ids, one per turn | Works. Per-call `llm.call.*` events are not kept in the session store, so per-call cost is not visible. `stats.tool_calls` said 1 for a turn that ran `read_issue` twice after the closure judge continued it, so receipts count from the tools and keep the runtime's number beside it |
| Sessions (`session_id`) | The draft turn continues the check turn's session; a retry starts a fresh one; `--session` continues yours | Works |
| Closure judge (observed) | Writes the turn's final answer | It is told to keep any answer format the user's request asked for, so the starter puts the format in the message, not only in the instructions. A JSON answer voids its verdict on every provider except Portal (#1087, `repro_6`), so the starter asks for labeled lines. When it answers in prose anyway, the code accepts the answer only if it names one issue the agent read and that issue repeats the error |
| `APIRuntime.from_config_path`, `process_mode: single-process` | One in-process runtime per command, no daemon left behind | Works. Two problems found (findings 2 and 3) |
| `forced_tools` | Tried to force the first search, then the first read | Dropped: not enforced on Ollama (one forced run made 0 tool calls), and forced runs answered in prose. Known as #724 and #909 |
| `output_type` (typed output) | Tried for the `Verdict` model | Not used: a validation failure drops the run's stats and ids (#990, #1123). The starter parses the labeled lines in `result.text` into the pydantic `Verdict` itself |
| Freshness classifier and verifier | Observed on every turn (1 `freshness_classify` call) | When the model skips tools, the answer is replaced by a refusal with malformed text (finding 7) |
| Ollama provider | `local` profile, timeout raised to 300 s (#898) | Works, with a catch: it sends no `num_ctx` and its config cannot set one (#725, `repro_7`), so the server's 4,096-token default cut every act call (4,366 to 4,468 tokens, evaluated as 3,685 to 3,788). `starter init` runs a `num_ctx` 8192 variant of the model, and `starter doctor` warns without it |
| OpenAI-compatible provider (Cortensor Portal) | `portal` profile written in the shape `openminion setup` uses; `starter doctor` checks the key with `GET /v1/models`; `--model` picks a Portal model per run | Run live on Dec 15 with a free key: tool calls work on `oss-20b` and `gemma4` (both read #603). No run finished: on `oss-20b` Portal answered the closure judge's forced tool call with HTTP 502 (finding 11, `repro_10`); on `gemma4` the judge passes, but Portal's router timed out at 437 s in both runs. See the Portal table below |
| Cortensor provider (router) | `router` profile with an explicit session id; doctor warns about session 1 (#1133) | Config built; the keyless trial route is unreachable through the provider (finding 1); no own router node |
| `openminion config init` and `setup` | `starter init` builds on `config init`, then adds agents in `setup`'s shape | Works. `setup --json` only works with `--list-providers` (finding 4) |

## Measured cost of one turn (local `llama3.1:8b`)

| Run | Model calls | Tool calls | Input tokens | Time |
|---|---|---|---|---|
| Plain tool turn ("Check order A-104"), default config | 8 (act 3, entry 2, freshness 1, judge 1, reflect 1) | 1 | 16,180 | 54.5 s |
| Same, `memory_enabled=false` | 7 | 1 | 14,677 | 43.2 s |
| Explain a known error (#603), check turn, default window | 8 (act 3, entry 2, freshness 1, judge 1, reflect 1) | 1 | 21,402 | 77.4 s |
| Explain an unfiled error, check turn (the model claimed #717), default window | 8 (act 3, entry 2, freshness 1, judge 1, reflect 1) | 1 | 21,393 | 76.6 s |
| Same check turn when the answer was JSON (before the fix) | 8 (act 4, entry 1, freshness 1, judge 1, reflect 1) | 2 | 19,912 | 83.7 s, then "closure judgment unavailable" |
| Known error (#603), 8k window: first attempt answered without reading | 3 (entry 1, freshness 1, reflect 1) | 0 | 4,733 | 20.7 s, then a retry |
| Same error, the retry: read #629, then #603; right workaround | 12 (act 5, entry 3, judge 2, freshness 1, reflect 1) | 2 | 33,075 | 135.1 s |
| Unfiled error, 8k window, check turn | 7 (act 3, entry 1, freshness 1, judge 1, reflect 1) | 1 | 19,127 | 70.3 s |
| Same error, draft turn (one `save_report_draft` call, approved) | 8 (act 3, entry 2, freshness 1, judge 1, reflect 1) | 1 | 17,391 | 59.1 s |

The 8k rows are single runs on Dec 14 and vary run to run; they show the cost range, not an
average.

Why it matters for Cortensor: Portal completed 226 of 502 requests in the 24 hours to Dec 14
12:28 UTC (45%, public status API). If each of a turn's 8 calls had that chance on its own,
0.45^8 = 0.2% of turns would finish without a failed call, and OpenMinion does not retry
Portal calls (#888). `starter doctor` prints this with today's numbers.

## Portal, live (Dec 15, free key, OpenMinion 0.1.26)

| Run | Model | What happened | Time |
|---|---|---|---|
| One tiny request per model (07:37 UTC) | `oss-20b`, `gemma4`, `oss-120b`, `qwen` | `oss-20b` 200 in 18 s (empty text: its 16-token cap went to reasoning); `gemma4` 200 "OK" in 12 s; `oss-120b` 502 `router_error` in 2 s; `qwen` 504 `router_timeout` after 438 s | |
| Explain #603, check turn, attempt 1 | `oss-20b` | entry 1 and act 2 calls, `read_issue(603)` worked; the closure judge got 502 "Model tool arguments do not match the advertised schema"; turn voided | 543 s |
| Same, attempt 2 (fresh session) | `oss-20b` | same judge 502; the freshness classifier and fact extraction got 502s too | 722 s |
| `repro_10`: the judge's own tool call, 3 tries per model | `oss-20b` / `gemma4` | `oss-20b`: two schema 502s, one `router_v4_correlation_mismatch` 502; `gemma4`: two valid verdicts (43 s, 45 s), one router timeout | 11 min in all |
| Explain #603 with `--model gemma4` | `gemma4` | entry call 186 s, `read_issue(603)` worked; next act call: 504 "Router pool timed out." | 624 s |
| Same, retried | `gemma4` | first call: the same 504 | 489 s |

Portal's status page showed "Partial service disruption" all day (229 of 508 requests
completed in the 24 hours to 08:20 UTC). Every failure above has a gateway request id in
`upstream/FINDINGS.md`, finding 11.

## Not tested in this round
MCP, A2A, skills, cron and scheduled runs, subagents and handoffs, the daemon process mode, and
router inference on our own node (we run none).
