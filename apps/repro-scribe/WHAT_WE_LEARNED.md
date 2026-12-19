# What We Learned

Building Repro Scribe on `openminion 0.1.23` (commit a55a98a, Python 3.14, Linux aarch64) with free-tier models (Gemini
`gemini-flash-lite-latest`; Groq `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`). Each finding has a repro, the evidence we captured, and an
actionable suggestion. We searched the issue tracker for each one (with Repro Scribe itself) before writing it down.

## F1. A minimal turn sends ~10.8k tokens, so free-tier models refuse it (HTTP 413)

- **Repro:** `findings/f1_prompt_size.py` against the local capture endpoint (see findings/README.md).
- **Evidence:** "Reply with OK" with no user tools sends one 43,294-byte request: a 17,717-character system prompt and 8 built-in tool
  schemas (24,922 characters; `plan` alone is 5,881). `openminion doctor --check-turn` on Groq's free tier fails with
  `HTTP 413: Request too large ... on tokens per minute` on both `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`.
- **Impact:** a new builder on a free tier sees the doctor smoke test fail before writing any code.
- **Suggestion:** a documented "lean" entry profile (only `tool_request`/`respond`/`clarify` exposed on the first call), or lazy loading
  of the large planning schemas; at least name the request size in the 413 error and in the provider setup docs.
- **Related:** #619 (inactive tool directory adds ~2.1k tokens).

## F2. A model that omits `objective` in `task_update` ends the run with a clarify question

- **Evidence (logged provider traffic):** Gemini sent `{"task_update":{"operation":"start","expected_revision":0,"user_quote":"..."}}`.
  The JSON schema the runtime sends lists `required: ["operation","expected_revision","user_quote"]`; `objective` is only required
  in prose ("start/replace requires a resolved objective"). `updated_task_context` then raises "A new task requires an objective" and the
  turn ends with "I could not safely update the task conditions. Please restate the current task and its required conditions."
  Every run before our workaround (5 of 5) ended this way; the two we logged both lacked `objective`. Workaround: one line in our
  instructions.
- **Suggestion:** express the rule in the schema (`if operation in [start, replace] then required objective`), or retry once with
  the validation error instead of ending the turn.
- **Related:** #719 (invalid optional task_update on a first turn) is the same family; our evidence adds the schema cause.

## F3. Long `Agent(instructions=...)` are cut silently: in our test 24 of 40 rules never reached the model

- **Repro:** `findings/f3_instructions_truncated.py` (2,159 characters, 40 numbered rules).
- **Evidence:** only rules 1-16 appear in the provider request; the identity block ends with `...[truncated]`. The cap comes from the
  context budgets (`identity_tokens` = 160 for `decide`, 180-220 for other purposes). The identity budget owner does record the
  truncation internally, but the SDK caller is not shown it: no log line, no error, nothing in the run result. The cut-off point is not
  a fixed character limit: it depends on the turn's purpose, configuration, the other identity sections and the token estimator.
- **Impact:** output rules placed at the end of the instructions (formats, "never do X") silently stop working. Our first version lost
  its JSON rules this way.
- **Suggestion:** carry the existing truncation facts through to the caller (run metadata/telemetry, no instruction text in
  diagnostics), and say in the `instructions=` docs that long instructions share a bounded identity budget. Keep the budget itself
  owned by the context service: no automatic increase and no silent rewriting.
- **Status:** reported as openminion#811; a maintainer confirmed the bounded-context path at the component level (2,039 characters
  in, 655 kept on the `decide` budget, `truncated=True`) and asked for a bounded caller-visibility change. Our fix PR #812, merged into `dev` on 27 Nov 2026 (`0d08e96`), does that:
  the identity manifest and turn telemetry report that the identity budget truncated, with the cap and the tokens used, and 4 tests
  (3 of them fail when the change is reverted).

## F4. `output_type` is validated but never shown to the model; with tools the final text is a closure summary

- **Evidence:** across all 9 provider requests of one run, the BugReport field names never appear, no `response_format` is sent, and the
  turn's final text was the closure's `final_answer` prose, so `AgentOutputValidationError` was raised although the model had produced
  JSON in an earlier step.
- **Workaround we use:** two passes. An investigator Agent with tools, then a tool-less writer Agent with `output_type` whose message
  carries the JSON schema and the tool results.
- **Suggestion:** pass the pydantic schema as `response_format`/`json_schema` where the provider supports it, or append it to the final
  answer instruction when `output_type` is set.
- **Related:** #720 (closure judge can replace a valid output_type answer), #803.

## F5. One short tool turn is 8 model requests; a 4-agent pipeline is ~40, which is minutes on Portal

- **What we saw:** the gateway ledger counts every request. A one-tool turn (`probe_lookup` then answer) made 8 requests: memory
  extraction, 3 tool-loop steps, freshness classifier, a "blocking_reason/remaining_work/status" step, the completion critic and a
  final-answer step (`AgentRunResult.stats["llm_calls"]` agrees: 8). One Repro Scribe run with two hunters made 39.
- **Why it matters on Portal:** a tiny direct Portal call took 18-22 s (20 Nov). At that latency an 8-request turn is 3-4 minutes
  before any retry, so a plain `Agent.run("Capital of France?")` on Portal oss-20b took 272 s for us.
- **Ask:** a documented "lean turn" switch (skip memory extraction / freshness / critic for tool-less or structured-output agents),
  and per-step counts in `stats`. Repro: `repro-scribe probe --backend loopback --json` (column `model_requests`).

## F6. Editing a model connection's `base_url` does not change where `Agent(...)` sends requests

- `openminion setup --provider cortensor-portal` writes the endpoint twice: `agents.<id>.model_connections.<conn>.provider_config_overrides.base_url`
  and `providers.openai.base_url`. We pointed only the connection at a local gateway; SDK `Agent.run()` still went to
  `https://api.cortensor.app/v1` (Portal answered 401 for our placeholder key, with a `gw-…` request id). Pointing
  `providers.openai.base_url` at the gateway worked. Expected: the connection override applies, or setup writes one place.
  (Repro Scribe's `gateway.write_home` patches both; see the comment there.)

## F7. oss-20b on Portal: the reply can be a text pseudo-call, returned to the caller as the answer

- `Agent(instructions="Answer in one word.", model="oss-20b").run("Capital of France?")` through the `cortensor-portal` preset
  returned `'openminion: Respond(answer=Paris, freshness=Known)'` after 272 s (`stats`: 1 LLM call). The model wrote OpenMinion's
  `respond` tool call as plain text; the hybrid tool-call parser did not pick it up, so the raw text became the reply.
  Ask: parse `Name(key=value, …)` text calls for the internal `respond` tool, or retry with `tool_choice` forced.

## F8. A `Handoff` is classed as a local write of unknown reversibility, so it needs approval

- Without an `approval_callback`, `Agent(handoffs=[Handoff(target=peer)]).run(...)` ends with the reply
  `Policy confirmation required. transfer_to_peer · Risk: write · Side effects: local · Reversibility: UNKNOWN_REVERSIBILITY`, and the
  peer never runs. With a callback that returns True it works (probe `handoff`). A delegation to a peer agent is not a write; at
  least `Handoff` could carry its own risk class, or the docs could say a callback is required. Repro: `repro-scribe probe --only handoff`
  (it passes because the probe supplies the callback; remove it in `check_handoff` to see the policy reply).

## F9. Replies start with the agent id

- `AgentRunResult.text` is `"openminion: ok"`, not `"ok"`. Every caller that shows or parses the text has to strip the prefix
  (`cli.speech`). Expected: the prefix only on console surfaces, or a documented field without it.

## F10. Cortensor Portal answers 502 when the model returns a function the request did not offer, or wrong tool arguments

From our live run (20 Nov 2026, 17:53-18:01 UTC, `examples/portal-run/`), on OpenMinion's forced structured step (`tool_choice`
= `submit_output`, memory extraction) and on a tool-loop step:

| Step | Alias | Status | Portal message | Request id |
|---|---|---|---|---|
| memory extraction | oss-20b | 502 | Model returned a function that was not advertised in this request | gw-5faa3e1f-21ca-4d2c-ac3f-5b1b00f21b41 |
| memory extraction | gemma4 | 502 | same | gw-967b3cda-3319-4433-8191-ef78b5a444f6 |
| memory extraction | oss-20b | 502 | same | gw-1867fffe-b067-40b6-8322-fd1531bf5f8e |
| tool loop | gemma4 | (none) | client read timeout after 150 s | - |
| tool loop | oss-20b | 502 | Model tool arguments do not match the advertised schema | gw-fe6ad957-4d8a-4dec-a649-73381ac2b2da |
| tool loop | gemma4 | 200 | rerouted by the gateway; the turn went on | gw-7c161f6e-4905-4c59-a797-6be26794d29e |
| freshness classifier | gemma4 | 502 | Model tool arguments do not match the advertised schema | gw-c6fde689-4911-468e-8cd0-84fcc51eef6c |
| freshness classifier | oss-20b | 502 | same | gw-1497727a-2f22-4ba3-81ec-a0341acd6857 |
| freshness classifier | gemma4 | 500 | Router V4 request failed before model completion (`router_v4_internal_error`) | gw-43bc06fe-c290-4e14-bb21-b76d93ea03b2 |
| tool loop | gemma4 | 200 | first try | gw-5a04849c… |

Outcome, stated plainly: the investigator ran its tools (reproduce + environment), but its turn hit our 900 s turn limit after 4
model requests took 823 s in total, so this live run did not reach the writer. On Portal today a full 4-agent run (~40 requests)
does not fit any sensible timeout; this is why the offline loopback backend exists and why F5 matters.

A 502 tells a client to retry, but these are model-output validation errors: a retry on the same alias usually fails the same way.
Ask: a 4xx/422-style status (or an error `type` field the SDK can branch on), and for forced `tool_choice`, constrained decoding or a
single server-side retry. On the OpenMinion side, the preset note "requests do not automatically retry" is exactly what the
gateway's retry + reroute covers.

**Still the case on 18 Dec 2026.** A dedup-benchmark run of the duplicate hunters on Portal (12:36-14:04 UTC, gemma4 + oss-20b,
`bench/dedup/runs/2026-12-18-portal/NOTE.md`) got 2 answers in 51 attempts: 18 were these F10 502s (10 "tool arguments do not
match the advertised schema", 8 "function not advertised"), 2 were "did not contain the required tool call" (F11), 5 were
"Router capacity is temporarily full" 503s and 24 were 150 s read timeouts. Every attempt's request id is in that NOTE and ledger.

## F11. A complete live Portal run: it finished, and it showed why the self-check must cover more than duplicates

Second live run (20 Nov 2026, 18:08-19:27 UTC; `examples/portal-run/live2/`), `--backend portal --models gemma4,oss-20b
--consensus 1 --timeout 3000`, search results from the recorded fixture:

- **It completed end to end**: investigator → duplicate hunter → writer → approval → saved draft, in 61 minutes.
- **The gateway did the heavy lifting**: 19 model requests, 4,688 s of model time, 13 retried, 9 rerouted to the other alias,
  9 still failed after 3 attempts (OpenMinion carried on past failed memory-extraction / classifier steps). Attempt errors:
  17 client timeouts (150 s), 9 × 502 "Model tool arguments do not match the advertised schema", 4 × 502 "Model returned a
  function that was not advertised", 1 × "Model response did not contain the requested…". 24 Portal request ids are in the ledger.
- **The model cut corners, and v0.2's self-check let the report through** (`checks: ["ok"]`): the investigator called only
  `reproduce` (never `capture_environment`), the hunter never called a search tool, and the writer then said "Reproduced here: no"
  for an exit-2 failure and invented "Python 3.11, OpenMinion 0.3.0" (real: 3.14 / 0.1.23).
- **Fixed in v0.2.1**: `check()` now also rejects a "not reproduced" claim for a failing command, an environment line without a
  `capture_environment` call (or with a different openminion version), and "no duplicates" when no search ran. The test
  `test_check_rejects_the_real_portal_live2_report` replays the real trace of this run (tests/fixtures) and must find all three.
- **Ask (OpenMinion)**: `forced_tools` forces one tool; a way to require a *set* of tools before the turn may close (here:
  `reproduce` and `capture_environment`; for the hunter, at least one search) would stop the model closing early.

## F12. An inspect command starts a daemon that outlives it (0.1.27)

On a fresh home, `openminion status tools` (an inspect command) starts `python -m openminion.daemon serve` on 127.0.0.1:18789 and
the daemon is still running after the command has returned; the only hint is `source=daemon` in the output. It comes from the
`runtime.daemon_auto_start` default (true), so it is a design choice rather than a crash, but a surprising one in CI or a script:
the job ends with a server still listening, holding the home's files. `status readiness` says it runs "without starting runtime";
the other inspect commands could do the same, or print that they started a daemon. Repro: `python bench/cases/status_tools_daemon.py`
(exits 1 while it happens). Repro Scribe noticed it in its own sandbox: `reproduce` now stops anything left running in its temp home
and reports `left_running_after_exit`. Not in the 18 Dec issue snapshot; related: #1054 (daemon outlives its deleted home).
Reported upstream as openminion#1289.

## F13. `openminion tasks list` prints ~67 INFO bootstrap lines on stderr (0.1.27, new variant of #882)

A plain listing command on a fresh home writes the runtime's bootstrap and migration INFO logs to stderr. #882 reports the same for
`doctor --json`; this is the same root cause on another command. Repro: `python bench/cases/list_info_logs.py`.

Cause: `cli/commands/run.py` turns default INFO logs off when `OPENMINION_LOG_LEVEL` is unset (`logging.disable(logging.INFO)`),
but `cli/main.py` builds `APIRuntime.from_config_path(...)` for every other `needs_app` command without that guard. Checked from
outside on 0.1.27: with INFO disabled around that branch, the same `tasks list` writes 1 stderr line instead of 49, and
`OPENMINION_LOG_LEVEL=INFO` brings all 49 back. Reported upstream as openminion#1290, with the fix offered as a PR.

## F14. OpenAI-compatible providers: "unsupported tool" and empty responses end a turn

On Gemini's OpenAI-compatible endpoint, some turns end in `ProviderError: openai response returned an unsupported tool` or
`EMPTY_PROVIDER_RESPONSE`. A fresh session usually passes. Repro Scribe now retries the investigator's evidence in plain Python,
each hunter up to 3 times and the writer up to 3 times, all in fresh sessions, and logs every failed try in the trace
(`step_failures`, `writer_retries`). The benchmark counts these instead of hiding them (bench/RESULTS.md).

## F15. A request over 12,000 characters is refused, and with `output_type` it looks like a schema error

On 0.1.27 the writer's request (schema + notes + tool results) reached 12,483 characters on a model with long tool outputs. The run
ended with `AgentOutputValidationError`, and the "raw text" was the runtime's own refusal: "This request is too long to start as a
task: it has 12,483 characters, and the task context holds a new request word for word only up to 12,000. Please shorten it or split
it into smaller requests." Nothing in the SDK API exposes the limit, and the refusal is returned as if the model had said it. Repro
Scribe now keeps every writer request under 11,500 characters (search results trimmed to number/title/url first) and has a test for
the budget. Already filed upstream as #804 (we found it independently; it is still open on 0.1.27). Ask: a typed error, or a documented
constant, for this limit instead of reply text.

## What the benchmark taught us (18 Dec, 9 real failures)

- **Consensus is what makes "duplicate" safe.** Single hunters sometimes call a near-miss a duplicate (#1171 for the output_type
  case, whose real duplicate is #853); with two models that must agree, it stays RELATED and nobody's bug gets closed by mistake.
- **Recall depends on the search words.** `sessions list` fails with the same missing-config message as #573, whose title talks about
  "first-run missing-config error". In run 1 the hunters searched "config file not found" and "agents.json"; #573 came back 7th
  for one query and neither hunter picked it. We did not tune the search to the cases.
- **Models skip evidence tools under load.** Plain Python now runs `capture_environment` and `reproduce` itself when the model did
  not, and records it in `model_skipped`. The report can only cite real output.
- **The self-check earns its place.** When both hunters failed, the writer still named a search hit as a duplicate; the self-check
  rejected the report (`duplicate #N was not confirmed by the duplicate hunter`) instead of saving it.

## Smaller notes

- `openminion doctor --json` prints plain text and exits 2 when the config is missing; scripts parsing `--json` break (Repro Scribe
  report in examples/reports; covered by #573's missing-config family).
- `doctor --json` reports `"provider": "openai"` in its summary when the configured provider is Gemini (it uses the OpenAI-compatible
  adapter); the configured provider id would be clearer.
- Gemini `gemini-flash-latest`, `gemini-3.6-flash` and `gemini-3.8-flash` hit the 90 s turn timeout under load (`TurnTimeoutError`);
  `gemini-flash-lite-latest` answered in 40-90 s per Repro Scribe run.
- Groq's edge rejects Python's default user agent; OpenMinion's adapter is fine, but our own probes had to send one.
