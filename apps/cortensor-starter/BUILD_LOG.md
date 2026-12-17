# Build log: Cortensor Starter (Hackathon #5)

Measurements and findings, dated, so claims in the README and the PR stay sourced.

## 2026-12-14 (Mon)

### Model calls per turn (OpenMinion 0.1.26, local Ollama llama3.1:8b, one tool turn "Check order A-104")
One run each, so treat as indicative. Config made by `openminion setup --no-chat --agent local --provider ollama --model llama3.1:8b`.

| Variant | Model calls (by purpose) | Input tokens | Output tokens | Time |
|---|---|---|---|---|
| default | 8 (act 3, entry 2, freshness 1, judge 1, reflect 1) | 16,180 | 396 | 54.5 s |
| runtime.memory_enabled=false | 7 (reflect 0) | 14,677 | 272 | 43.2 s; reply was raw working-state JSON (rerun to check) |
| self_improvement.enabled=false | 7 (entry 1) | 13,867 | 333 | 43.1 s |
| both + complex_request_plan_policy=off | 7 (reflect 0) | 14,685 | 280 | 43.7 s |

Echo provider, no tools: 4 calls (entry 1, freshness_classify 2, reflect 1), 0.4 s.

Takeaway: config knobs trim 8 calls to 7; the brain loop itself (act, entry, freshness, judge) dominates. Portal 24h completion at 12:28 UTC: 226 of 502 (45%), p50 17.6 s, p95 436.6 s. If calls failed independently, 0.45^7 is about 0.4%.

### Router trial route (measured ~12:35 to 12:45 UTC)
- `POST https://router1-m1.cortensor.app/api/v2/trial/completions`: nginx 404 in 1.0 s.
- `POST https://router1-m1.cortensor.app/api/v1/trial/completions` (session 133, one-word prompt, max_tokens 64): nginx **504 Gateway Time-out after 301.0 s**.
- Router `/about` at 12:31 UTC: uptime 2,338,740 s (27 days), `tasks.processed_since_start` 0, `processed_last_24h` 0, trial limit 1 request per 900 s, trial completion session 133. Endpoint list has v1-only routes: `/api/v1/trial/completions`, `/api/v1/x402/completions`.

### Candidate findings (duplicate search still to do)
1. Cortensor provider rewrites any `/api/v1/` base URL to `/api/v2/` (`_normalize_cortensor_base_url`), but the router's trial and x402 completion routes exist only under `/api/v1/` (`/api/v1/trial/completions`, `/api/v1/x402/completions`); the rewritten `/api/v2/trial/completions` returns nginx 404. So OpenMinion cannot use the keyless trial route or the x402 route.
1b. Cortensor side: the public trial completion route timed out at the proxy (504 after 301 s) and the router reports 0 tasks processed since start, so the keyless path gives builders no inference today.
2. `openminion setup --agent portal --provider cortensor-portal` makes `portal` the default agent; without `CORTENSOR_API_KEY`, `APIRuntime.from_config_path` then fails for every agent, including `Agent(agent_id="local")` ("OpenAI provider selected but API key is missing").
3. `openminion setup --json` fails with "--json requires --list-providers" (help text lists --json as a general flag).
4. `openminion setup --provider cortensor-portal --no-chat` without the key fails ("confirm local config storage interactively") even though the config only stores the env var name.
5. Invalid `runtime.process_mode` values silently become "daemon" (`_normalize_process_mode`).
6. Agent reply prefixed with the agent name ("local: ...") on Ollama (known: #1022).
7. Possible: with `runtime.memory_enabled=false` the reply was internal working-state JSON. Needs reruns.
8. `Agent(output_type=...)` only validates after the run (no schema reaches the prompt), and when validation fails `AgentOutputValidationError` carries `raw_text` but not the run's `stats`, `metadata` or `run_id`, so a caller cannot log what the failed run cost. The starter parses `result.text` itself to keep receipts.
9. Freshness guard text: when the model skips tools on a question the classifier marks live-data, the reply becomes "I couldn't provide a grounded current general answer because Missing live-data evidence for a freshness-sensitive answer.. Please retry..." (double period, capitalised reason mid-sentence, `general` domain shown to the user). Seen 13:39 IST on llama3.1:8b, 3 model calls, 0 tool calls.
10. `forced_tools` is a request, not a guarantee, on Ollama: with `forced_tools=["search_known_issues"]` one run made 0 tool calls (the model answered JSON at entry; 3 calls), another made 2 (15 calls, 29,472 tokens in, 86 s). Entry narrows the tool list to the forced tool plus `clarify`, but nothing sets a required tool choice. Check `resolve_forced_tool_command`: custom tools return `forced_tool_missing_args`.

### Starter explain runs (local llama3.1:8b, OpenMinion 0.1.26)
- 18:09 IST, agent searches itself: 3 calls (entry, freshness_classify, reflect), 0 tools, 19.9 s, freshness refusal text. Plain search after the run listed #629 then #603 (GitHub `sort=updated`; switched to best match).
- 18:12 IST, `forced_tools=["search_known_issues"]` + JSON-only instructions: 3 calls, 0 tools, 18.5 s, valid JSON "No known issue matched" (ungrounded).
- Scratch test, one tool, forced, short instructions: 15 calls (act 8, entry 3, judge 2, freshness 1, reflect 1), 2 tool calls, 29,472 tokens in, 86.3 s; reply named the issue but gave a generic workaround, with the "local: " prefix.
- Design change: the code searches first (no model) and prints the closest issues; the agent is forced to read the best match; the code checks the verdict's issue number against tool evidence.
- 18:16 IST, that design (all 3 tools, `forced_tools=["read_issue"]`): read #603, read #629, searched "session ownership ValueError", then a repeated call; reply "[act] repeated identical tool calls detected without reaching a final answer." 11 calls, 4 tool calls (1 error), 31,377 tokens in, 99.7 s.

### Setup comparison (18:19 to 18:27 IST, local llama3.1:8b, candidates in the message, one run each)
| Setup | Known error (#603) | Unfiled error (key-less default agent) |
|---|---|---|
| A: read + draft tools, read forced | read #603, right answer in prose, no JSON; 8 calls, 88.2 s | read #717 (unrelated retry issue) and called it known: wrong; 8 calls, 76.6 s |
| B: read + draft tools, nothing forced | read #603, valid JSON, high confidence; workaround given as `--reset-session`, which #603's own table says does NOT recover the session (correction, Dec 14 19:30 IST: the issue's working route is `run --session <new-id>`); 8 calls, 87.2 s | read #717, then asked to save a report draft (approval declined in the test); 5 calls, 38.9 s |
| C: all 3 tools, read forced | read #603 and #629, inconclusive prose; 9 calls, 91.2 s | (see below) |
Picked B, plus the search tool only when no candidate matched. `forced_tools` dropped (Ollama does not enforce it, #724, and forced runs answered in prose).

### Setup B through the real CLI (18:27 to 18:35 IST)
- Known error: read #603 at 22 s, then read #629, then "Turn failed." at 83.6 s; reply `[act] closure judgment unavailable; turn marked unverified and stopped.` 8 calls (act 4, entry 1, freshness 1, judge 1, reflect 1), 2 tools, 19,912 tokens in.
- Unfiled error (`--yes`): read #717; then OpenMinion asked to approve `save_report_draft` with **no arguments** (empty title and body), approved by `--yes`, the call ran with nothing; then a second approval with a real title; a draft was saved, but its body had a model-invented "Version": "0.1.19". Final answer free text ("Update your local environment to use the default provider 'portal'"). 11 calls (act 7), 3 tools, 33,515 tokens in, 108.2 s.
- Fixes: retry once on a runtime stop message; the tool refuses an empty draft; versions, platform and the pasted error are appended by code; the prompt says not to guess versions.

### Rerun after those fixes (18:33 to 18:35 IST)
- Known error: read #603, valid JSON, high confidence, but no workaround this time. 8 calls, 21,355 tokens in, 77.4 s.
- Unfiled error: answered "no known issue" at entry, **0 tool calls**, no draft. 3 calls, 4,489 tokens in, 18.8 s. Ungrounded.

### Cause of "closure judgment unavailable": JSON answers (known upstream #1087, #1050)
The closure judge returns its verdict through `submit_output`; `LLMCTLBridgeProvider` decodes every JSON-looking string in tool arguments (`_decode_bridge_json_like`) unless the provider is Cortensor Portal (`_preserve_provider_tool_arguments = is_cortensor_portal`). Our instructions asked for a JSON answer, so the judge's `final_answer` became a dict and `_normalize_closure_judgment` raised `judge.final_answer must be string|null`. `repros/repro_6_json_final_answer.py` shows it without a model. #1021 covers the stop message arriving as `result.text`.

### Design v3 (18:40 IST)
- Answer in six labeled lines (Known, Issue, Confidence, Summary, Workaround, Next step), parsed in code; JSON still accepted.
- Check turn: only `read_issue` (plus search when no candidates). An answer with no read, or a runtime stop, gets one retry in a fresh session.
- Draft turn only when the verdict says "not known": same session, only `save_report_draft`, approval-gated.
- Each turn writes its own receipt (`step` check or draft, `attempt`).
- Not yet seen upstream (duplicate search Dec 14 found nothing close): OpenMinion asks the approval callback about a tool call whose required arguments are missing. Needs a repro before filing.

### v3 and v4 runs (18:39 to 18:51 IST, llama3.1:8b)
- v3 known: #603 high, correct; only 3 of 6 lines came back (no summary or next step). 9 calls, 24,811 tokens in, 82.9 s.
- v3 unfiled: called #717 a known issue (low confidence). Wrong: #717 is about 429 retries.
- Fixes: the six-line format now also goes in the message (the closure judge keeps a format the user's request asks for); a stricter "Known: yes" rule; code evidence check (`quoted_phrase`: the named issue must repeat a phrase of the error; #603 and #629 repeat the whole error, #717 repeats nothing).
- GitHub core quota (60/hour unauthenticated) ran out at 18:47 IST from testing; reads now come from the search response (full bodies), tested with the core quota at 0.
- v4 known (`--raw`): all six lines as a bullet list, `Known issue: #603`, evidence "word for word". 8 calls, 21,402 tokens in, 77.4 s. The model wrote "Workaround: Not specified in the issue, but it may be possible to ..." (a guess) and the parser glued a trailing paragraph onto "Next step"; both fixed.
- v4 unfiled: `Known: yes, #717, Confidence: high` (wrong, high confidence). The evidence check marked it "Possible match" with a warning, but the draft rule then needed low confidence, so no draft. Rule changed: the code decides; no repeated phrase means a draft is offered.
- v5 known: read #603 and #629, then the closure judge closed in prose ("...GitHub issue #603."). 8 calls (act 4), 2 tools, 20,127 tokens in, 60.2 s. Added recovery: prose naming exactly one read issue that repeats the error counts as known.
- v5 unfiled: the draft turn wrote the report as its reply, 0 tool calls (entry phase, mode "respond"). Fixes: "you must call save_report_draft" in the draft message, one nudge in the same session, then the report text is offered behind the same approval and saved by code (receipt step `draft-save`, 0 model calls). The draft message now carries the agent's summary only when the agent said "not known".

### v6 runs and what they exposed (about 19:00 to 19:10 IST, llama3.1:8b)
- v6 known: #603 high, evidence word for word, 8 calls, 21,546 tokens in, 75.0 s. Workaround `openminion run --session cli-run --reset-session`: WRONG, #603's results table shows that command failing with rc=1; only `run --session <new-id>` works.
- v6 unfiled: "#717 repeats no phrase" (right). Draft turn 10 calls (act 5), 69.6 s, two `save_report_draft` calls, both approved: the first had empty values, the second saved a body that was a printed Python dict.
- Check turn: 8 calls, 21,690 tokens in, 73.0 s.

### Why: two cuts the model never reports (about 19:10 to 20:10 IST)
- OpenMinion cuts each string of a tool result at 1,200 chars (`TOOL_MESSAGE_STRING_LIMIT`, 16 items, depth 8). `read_issue` sent 1,800 chars of #603; its results table starts past the cut. Known upstream as #790 (awaiting release).
- The Ollama provider sends no `num_ctx`, and `provider_config_overrides` rejects one (`ConfigError: Unsupported provider_config_overrides`). Ollama 0.22.1 defaults to 4,096 (checked: an 11,918-token prompt evaluated as exactly 4,096; `/api/ps` context_length 4096). Known upstream as #725, fix PR #737 open; the thread lacked server-side evidence.
- Measured with a logging proxy on 127.0.0.1:11435 and a replay of each request with num_ctx 32768: 3 of 9 calls were over 4,096 (the act calls: 4,366 / 4,401 / 4,468 true, evaluated 3,685 / 3,720 / 3,788, about 680 short, the size of the user message plus the CURRENT TASK block). Other calls 562 to 3,274.
- Also found: the per-connection `model_connections.<provider>` overrides apply only when a run selects that connection; plain runs read the agent's top-level `provider_config_overrides`. Our router profile had been using the default URL. Fixed in profiles.py with a test through OpenMinion's own resolver (fails without the fix).

### Fixes (about 20:10 to 20:20 IST; committed 20:31 to 20:40 IST as aa03b39, 739455b, f52ec57, 826f4c0, 964cc0c)
- `starter init` creates `<model>-ctx8k` via `/api/create` (`from` + `parameters.num_ctx 8192`, no download; `ollama rm llama3.1:8b-ctx8k` removes it) and uses it; `--keep-window` opts out. Doctor check "Ollama context window" warns otherwise.
- `read_issue` returns `opening` (700), `error_lines` (500), `what_works_or_fails` (1,100: table rows first, Cause/Suggested fix sections skipped). Snapshot refreshed with `error_lines` and `outcome_lines` (381 issues, 735 KB).
- Draft tool and approval prompt turn a dict or a printed dict body into markdown sections; an all-empty dict counts as empty.
- `contradicting_statement`: a workaround flag that the issue's rows or clauses only report failing prints as "none confirmed" with the issue's line. Checked on the live #603 body.
- Receipts count tool calls from the tools: OpenMinion's stats said 1 for a turn that ran `read_issue` twice after the closure judge continued it (`runtime_tool_calls` keeps its number). Not filed: no model-free repro.

### v7 runs on the 8k variant (20:22 to 20:29 IST), through the proxy
- Known: attempt 1 answered without reading (3 calls, 4,733 tokens, 20.7 s); the retry read #629 then #603: 12 calls (act 5, entry 3, judge 2, freshness 1, reflect 1), 33,075 tokens in, 135.1 s. Answer: #603 high, word-for-word evidence, workaround `openminion run --session <new-id>` (right). Total about 157 s.
- Unfiled: check 7 calls, 19,127 tokens, 70.3 s, "#717 repeats no phrase"; draft turn 8 calls, 17,391 tokens, 59.1 s, one `save_report_draft` call with a markdown body, approved, saved. Total about 131 s. The draft is thin ("Steps to reproduce: N/A"); the environment and the pasted error come from code.
- Replay: in both runs, 2 of 15 calls were over 4,096 (4,421 / 4,489 and 4,372 / 4,440) and Ollama evaluated them whole. Largest call 4,489, so 8k has room.

### Upstream and docs (20:33 to 20:42 IST)
- Duplicate searches: `num_ctx` -> #725 + PR #737; `TOOL_MESSAGE_STRING_LIMIT` -> #790 (+ closed PR #802); `_decode_bridge_json_like` -> #1087. Note: #725 was filed by chaboss-work for DriftCheck, another Cortensor Hackathon #5 entry.
- repro_7 (no num_ctx, config rejects it), repro_8 (1,200-char cut), repro_9 (a JSON-looking str argument decoded into a dict the tool rejects). `make repros`: 9 of 9 reproduce. FINDINGS.md items 9 and 10 written as comments for #725 and #790.
- 73 offline tests pass.

### Fresh clone and the prose gap (20:43 to 21:00 IST)
- Fresh clone with `--demo` (20:43): setup 1 s, doctor 0 to fix (1 warning: Portal 219 of 489, 45%), 73 tests, demo 73 s. But the agent read #603 and #629 and closed in prose with no issue number: "creating a new session with `--session <new-id>` or ... `--reset-session`". Nothing could recover or check it.
- Fix (75d0d4b): a prose answer after reading gets one nudge in the same session (FORMAT_NUDGE); the follow-up turn is seeded with the issues already read, so the evidence check works and its receipt counts only its own calls. A prose answer that stays prose is checked for flags the read issues report failing.
- v8 known runs: one clean (#603, `--session <new-id>`, 9 calls, 81.8 s); one suggested "a different session id or `--reset-session`" and the check flagged it (9 calls, 81.1 s). "None confirmed" hid the good half, so (c501d4d) the CLI now prints the agent's suggestion, #603's rc=1 row for `--reset-session`, and #603's own `--session <new-id>` rc=0 row (`working_instead`, checked on the live #603 body).
- `--reset-session` came back in 2 of 4 runs after the window fix (once in prose).
- Fresh clone again (20:58): 75 tests pass; demo 104 s: attempt 1 answered without reading (3 calls), the retry read #603 and gave the right workaround (8 calls).

## Tue Dec 15: Portal, live

### Access (12:30 to 12:45 IST)
- Discord answer (Ryuma): Portal keys are self-serve. Found the site at portal.cortensor.network (cortensor.app is down with a 522, portal.cortensor.app does not resolve); sign-in by Discord, Google, X, MetaMask or email (Clerk). The user made a free key and saved it to cortensor-starter/.env (gitignored, now mode 600); runs use `uv run --env-file .env`.
- Doctor: key accepted; `/v1/models` lists gemma4, oss-120b, oss-20b, qwen. Ollama was down (Mac restart), so local runs wait.
- Starter fixes: doctor, profile and README point to the Portal page for a free key (9220fa7).

### oss-20b runs (12:46 to 13:07 IST)
- Two `explain --profile portal` attempts on #603: each read #603 with a working tool call, then the closure judge got HTTP 502 "Model tool arguments do not match the advertised schema." (89 s, 149 s), and the run returned only "closure judgment unavailable" (543 s, 722 s; 21 min in all). The freshness classifier and fact extraction got Portal 502s too.
- Neither message is in OpenMinion's code. A 5xx is a provider error, so `call_structured` raises and `call_structured_with_retry`'s ladder of simpler schemas never runs. New finding 11 (no GitHub match; #925's "advertised schema" hit is unrelated).
- Starter: `diagnose.py` reads the judge's error from OpenMinion's session store and the CLI prints it, receipts carry `cause` (a05e898).

### Model probe and judge repro (13:07 to 13:27 IST)
- One tiny request per model: oss-20b 200 in 18 s (empty text, 16-token cap spent on reasoning), gemma4 200 "OK" in 12 s (the Portal app labels it "No active capacity"), oss-120b 502 router_error in 2 s, qwen 504 router_timeout after 438 s.
- repro_10 (the judge's real `submit_output` tool, built by OpenMinion): oss-20b two schema 502s plus one `router_v4_correlation_mismatch` 502; gemma4 two valid ClosureJudgment answers (43 s, 45 s) plus one 504 (b0dd138).

### gemma4 runs (13:27 to 13:45 IST)
- `--model gemma4` added (a5ae07d). Run 1: entry 186 s, read #603, then 504 "Router pool timed out." after 438 s (624 s). Run 2: the first call hit the same 504 (489 s). No Portal run has finished.
- Receipts now keep run, request and Portal gateway ids when a run raises (2b5abc8, corrected in 010fc9e: OpenMinion's error carries only the provider's id, in `details["request_id"]`; its own run and request ids appear only in the gateway's "gateway turn failed" warning, so a log handler catches them for the turn). CLI advises `--model gemma4` for the judge 502 and explains router timeouts (564e29c). 82 tests.
- Portal status at 08:20 UTC: incident, 229 of 508 completed in 24 h; last 2 h 27 of 63, about half of that our own traffic. Stopped retrying to save the free quota.
- Docs: finding 11 with gateway ids, Building Blocks Portal table, What We Learned item 13, Status (d957329, 9f1e9b7). 80 tests; offline repros 9 of 9, repro_10 skipped offline.

## Wed Dec 16: demo film

### Recording the uncut run (00:07 to 00:15 IST)
Every take is the real `starter doctor` then `starter explain` on the `local` profile (llama3.1:8b-ctx8k on the laptop), recorded in a pseudo-terminal by the film's recorder and kept whole (the take's transcript, receipt and model calls are in runs/2026-12-16-take3/). Three takes; all three logged here.
- Take 1 (00:07 IST, 146.9 s): read #603, answered in prose; the six-line follow-up then called read_issue on #1, #2 and #3 and ended in prose. Cause: the follow-up reused the check turn's instructions ("You must call read_issue before you answer") and named nothing it had read. Fix (d993ea7): its own instructions (answer from what you read, call no tool) and a message with the error and each issue read, by number and title.
- Take 2 (00:11 IST, 98.2 s): #603 (high), evidence word for word, workaround `--session <new-id>` (right), but the next step said `openminion run --reset-session`, which #603's own table shows failing (rc=1). The check covered only the workaround line. Fix (8a7b6dd): the next step is checked too, and the CLI prints the warning under the line it is about. 84 tests.
- Take 3 (00:14 IST, 90.1 s): #603 (high), evidence word for word; the agent's workaround was "`--reset-session` or a new session id with `--session <new-id>`", and the CLI flagged `--reset-session` with #603's rc=1 row and showed #603's rc=0 row for `--session <new-id>`. Receipt: 7 model calls (act 3, entry 1, freshness_classify 1, judge 1, reflect 1), 1 tool call, 20,189 tokens in, 72.3 s. This is the film's take: the guardrail catching a half-wrong answer is the point.
- OpenMinion's session store has every `llm.call.completed` of take 3's run (5cc3575a...), so the film's calls script puts the seven calls on the take's clock: anchored on the judge ending at "Completed.", checked by the last act ending at "Evaluating results..." (agree within 0.00 s). The film shows them beside the terminal as they happen.

### The film
- Remotion with three.js shots, Deepgram Aura-2 voice (thalia), captions word-timed from Nova-3; bed and effects synthesized in code; 3:15. The run plays uncut at 1x with its clock, then holds on its last screen while the verdict is read (labelled as such).
- The narration's figures are checked against the take when the film builds (the film's build refuses to render otherwise): #603, 7 calls, 20,189 tokens, 72.3 s, Portal 242 of 532.

## Thu Dec 17: OpenMinion 0.1.27

- OpenMinion 0.1.27 is out (release notes: missing-plan recovery as typed results; doc clarifications for router session ids and MCP publication). In a throwaway venv, all nine offline repros still reproduce, and finding 4 too (`setup ... --json` exits 2 with "--json requires --list-providers"). The starter's 84 tests and the offline first run (init, doctor, explain, receipts) pass on 0.1.27. The files behind finding 11 (`modules/brain/adapters/llm/request.py`, `.../runtime.py`, `modules/brain/retry.py`, `modules/brain/schemas/closure.py`, `modules/llm/providers/bridge.py`) are byte-identical between 0.1.26 and 0.1.27. The pin stays on 0.1.26, the version every live run used.
- Portal at about 11:40 UTC (starter doctor, Portal's status API): 373 of 882 requests completed in 24 h (42%), p50 45 s, p95 437 s. Still degraded, so no `gemma4` agent run attempted. Ollama was not running on the Mac.
- Duplicate re-check for findings 1 to 4 and 11 against OpenMinion issues opened after Dec 14: none; related #1209 and #1230 are linked from the findings (queries in upstream/FINDINGS.md).
