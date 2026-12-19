# What we learned

Feedback on OpenMinion from building Follow-Through on 0.1.23 and moving it to 0.1.27. Each point names its evidence in this
repository; measured numbers are in `docs/TEST-RESULTS.md`, the building blocks and their gaps in
`BUILDING_BLOCKS.md`, scripts in `repro/`. Issue and fix status of each finding: [README, Upstream](README.md#upstream).

## The answer was in the pull request

On 16 December the sweep told me that 29 threads in openminion/openminion needed a follow-up. I checked each one. 7 were
right.

In 14 of them the contributor had already answered, only not on the issue. They had opened a pull request, pushed commits
to it, or replied to a review there. In 5 more, a maintainer had been active in the pull request that week. #926 is the
clearest one. A maintainer asked for a pull request on 3 December, the contributor opened #977, and my list still said
nobody had replied. A maintainer who trusted it would have chased someone who was waiting for them.

What changed:

- The rule looks at reviews, commits and comments in linked pull requests, and uses whoever acted last (ADR 0026).
- The audit script reads the same pull requests, and the old list is in its tests with the answers I checked by hand
  (Follow-up due audit).
- Still open: in #567 a maintainer acted last, but the message says the work is accepted and the merge is on hold. Only
  reading that message shows it must not be chased.

What would help in OpenMinion's process: a status label on the pull request too. All 280 open issues had one that day and
none of the 125 open pull requests did, so the only way to know whose turn it is was to read the last message.

## What worked well

- **`@tool` + approval callback is a real gate.** The callback receives the exact tool arguments, `deny`
  means no call, and a missing callback pauses the run. Follow-Through's only write to GitHub sits behind
  it (`tests/test_post.py`, Sandbox approval demo).
- **`base_url` on the built-in provider made offline testing cheap.** Pointing it at a local server lets
  the test suite run every agent path without a key, and lets a whole sweep be recorded and replayed
  (Key-free demo).
- **`openminion doctor --check-turn --json` with the `echo` provider** checks a home end to end without a
  key or spend; the JSON summary is easy to keep as evidence (Diagnostics).
- **`upsert_record` in memory** keeps one live record per key, which is the right shape for "remind once".

## What cost the most time, and what would help

1. **Typed output is checked late.** `output_type` validates only the final reply text, after several
   internal steps (entry, freshness check, act, judge, reflect); the schema is not sent to the model.
   A typed tool call that carries the schema fixed it for us (Fixture run, runs 1–4).
   *Suggestion:* send the `output_type` schema to the model, or offer a built-in "submit result" tool.
2. **Parallel children on one runtime are serial.** With decorated tools, `Agent.run` holds the
   registry lock for the whole turn; one runtime per worker cut a live sweep from 305 s to 94.5 s
   (Live sweep; `repro/shared-runtime-turns-run-one-at-a-time`; asked upstream as [#1222](https://github.com/openminion/openminion/issues/1222)).
   *Suggestion:* hold the lock for registration and unregistration only, or document "one runtime per
   thread" next to `subagent()`.
3. **Concurrent start-up races on SQLite migrations.** Several runtimes built at once on one file
   failed with `duplicate column name: canonical_event_id` (ADR 0004); concurrent first turns on one
   fresh runtime failed with `UNIQUE constraint failed: migrations.version`. Building runtimes one after
   another and one warm-up turn avoid both
   (`repro/concurrent-first-turns-race-on-migrations`; asked upstream as [#1223](https://github.com/openminion/openminion/issues/1223); fix proposed in [#1271](https://github.com/openminion/openminion/pull/1271), not merged).
   A traced run on 18 December names two owners: the session store migration (each agent's first turn
   builds its own store on `brain/sessions.db`, so its instance lock does not serialise them) and the runtime
   ledger migration on `openminion.db`. A maintainer asked for no process-wide lock and no retry. With both
   rechecked inside their write transactions, runtimes built together reach a third owner, the module Alembic
   upgrades, which share Alembic's process-wide context: fixing one race uncovered the next.
   *Suggestion:* recheck a pending migration inside its own write transaction, and build the session
   store once per runtime rather than once per agent.
4. **Unsupported tool argument types fail at run time.** A `datetime` parameter ends the turn before the
   handler runs (`repro/tool-datetime-argument`; filed as [#1220](https://github.com/openminion/openminion/issues/1220); fix proposed in [#1231](https://github.com/openminion/openminion/pull/1231), not merged). *Suggestion:* serialise with a `default=` for dates, or
   reject the type when the function is decorated.
5. **The freshness classifier can swallow a tool request.** A plain request whose payload contains dates
   was answered by the runtime itself with 0 tool calls; an explicit tool request avoids it (Sandbox approval
   demo). The accepted form changed in 0.1.24, see the next section. *Suggestion:* skip the freshness check when the turn's tools can answer it,
   or make it a per-agent setting.
6. **Scheduling needs a daemon, and the CLI does not say so.** `cron run` reports ok and `queued` with no
   daemon, and the run never starts (`repro/cron-run-ok-without-daemon`; filed as [#1221](https://github.com/openminion/openminion/issues/1221); fix proposed in [#1232](https://github.com/openminion/openminion/pull/1232), not merged). Every home also defaults to the
   same daemon port, so a second home on one host needs its own `runtime.ipc_port` (Scheduling).
   *Suggestion:* warn in `cron run` when no daemon answers; pick a free port or name the port clash.
7. **Memory could not answer "is this reminder still valid?" on 0.1.23.** `list` and the key lookup returned expired
   records, and namespace ids reject `/` (Reminder ledger; upstream #677). Expiry works since 0.1.24. I first wrote
   that there was no exact key lookup; that was wrong, `find_record_by_normalized_key` does it on both versions.
   Follow-Through still uses its own SQLite ledger (ADR 0018).
8. **Requests are not stable across runs.** Turn and capture ids, remaining time and the working folder
   are written into prompts, so a recorder must normalise them (Key-free demo). *Suggestion:* a
   "deterministic prompts" switch for tests.
9. **`skill ingest` needs a passwd entry for the user id.** In a container started with `docker run --user 1000`
   and no `USER`, `openminion skill ingest` exits 1 with `UNKNOWN` (`getpwuid(): uid not found`); setting `USER`
   avoids it (filed as [#1245](https://github.com/openminion/openminion/issues/1245); fix proposed in
   [#1246](https://github.com/openminion/openminion/pull/1246), not merged). *Suggestion:* decide what the operator id
   should be when the user has no name, then either use it or say that `USER` must be set. The error has a different
   shape on each Python version (measured 18 December 2026 with `docker run --user 4242`): Python 3.12 raises `KeyError`,
   and Python 3.13 raises `OSError` with that `KeyError` as `__cause__`. A fix can tell a missing user from a
   `PermissionError` by type and cause, without reading the message text.

## Moving from 0.1.23 to 0.1.27

What broke and what to change, for anyone with an agent on the same versions (ADR 0018, SDK 0.1.27):

1. **Write explicit tool requests as `tool <name> <JSON arguments>`.** Since 0.1.24 "Call <name> ..." no longer skips the
   freshness classifier. The new form is better: the arguments come from your message, not from the model.
2. **Check your model against the closure judge.** It forces `tool_choice`. A model that rejects that, such as
   `claude-sonnet-5-5`, ends every turn as "unverified" since 0.1.25. Keep the result through a typed tool call.
   *Suggestion:* retry once with `tool_choice: auto`, as the runtime already does for some other providers.
3. **Keep each sentence of a message on one line, or ask the model to leave `task_update` out.** One quote that joins two
   lines ends the turn. *Suggestion:* drop a bad optional `task_update` and keep the tool call, or compare quotes with
   white space collapsed.
4. **A fake model server in tests must answer the judge.** Return `submit_output` with `satisfied` and `next_action`.

## Cortensor Portal

17 December 2026, openminion 0.1.27, provider preset `cortensor-portal`, model `oss-20b`, one request at a time, timeout 480 s.

Getting in was quick: a free account, one API key, no card. `openminion setup --provider cortensor-portal --model oss-20b` knew the address and the key name already.

| What I ran | Runs | Passed | Median time | Slowest |
|---|---|---|---|---|
| Typed tool arguments | 3 | 0 | 486 s | 490 s |
| Dangerous tool, deny then allow once | 3 | 0 | 291 s | 438 s |
| Freshness classifier | 3 | 0 | 482 s | 489 s |
| Typed output | 3 | 2 | 212 s | 485 s |
| Closure judge, plain turn | 3 | 3 | 131 s | 221 s |
| Read one real maintainer message and answer "does it ask for something?" | 3 | 0 | 484 s | 494 s |

The first five rows are the provider matrix probes (`scripts/provider_matrix.py`, BUILDING_BLOCKS.md). The last row is
the sweep's real pull request job (ADR 0027) on three open OpenMinion pull requests, #1037, #980 and #750: the newest
maintainer message of each kind among the readings checked by hand, read in a fresh turn with no cache
(`scripts/provider_readings.py`). Raw runs: `docs/provider-matrix.json`. No charge: the Portal is a free preview.

- What worked: sign-up, the key and the preset. The plain turn passed 3 of 3 and typed output 2 of 3. Finished turns
  used 12,866 input and 2,258 output tokens in all, far under the account limit of 200,000 tokens per 2 hours.
  `/v1/models` listed `gemma4`, `oss-120b`, `oss-20b` and `qwen` at 07:33 UTC.
- What did not: every turn that needs a tool call. The three tool probes passed 0 of 9 and the real readings 0 of
  3: each hit the 480 s limit or ended in a provider error. The pull request reading is a tool job (fetch the
  message, then submit the answer with a quote), so `oss-20b` on the Portal cannot do it today.
- Why, from one diagnostic turn on 18 December (typed tool arguments probe, every HTTP exchange logged): before the
  agent's own request, OpenMinion sends an automatic fact-extraction request (`submit_output`, forced). The Portal
  held it for 438 s and answered HTTP 504 `router_timeout`; the agent's own request then had 39 s left and got
  HTTP 503 `router_capacity_full` after 4 s. The extraction's own `timeout_seconds` (20 s by default) never reached
  that request: OpenMinion drops it while building the context. Key-free repro on 0.1.27 and `dev`:
  [`repro/fact-extraction-timeout-dropped`](repro/fact-extraction-timeout-dropped/README.md). Filed as
  [#1293](https://github.com/openminion/openminion/issues/1293) on 18 December, with an opt-in fix proposed in
  [#1296](https://github.com/openminion/openminion/pull/1296) (a draft, not merged), related to
  [#634](https://github.com/openminion/openminion/issues/634) (another reporter, a different layer: what the value
  means once it is on the request).
- Correction: on 17 December this note said the provider errors carried no detail. They did. OpenMinion's
  `ProviderError.details` holds the HTTP status, the Portal's error code and message, and the gateway request id;
  `scripts/provider_matrix.py` saved only the error's type name. It now saves the status and the code as well.
- What I would change: make `brain.auto_fact_extraction.timeout_seconds` reach its request (or document turning
  extraction off for slow providers), and run the same probes on `oss-120b` before moving any reading to the
  Portal.

### With automatic fact extraction turned off

18 December 2026, 17:49 to 19:11 UTC, openminion 0.1.27, same preset, model, 480 s limit and one request at a time,
with `brain.auto_fact_extraction.enabled = false` in the agent's config: the column `cortensor-portal-facts-off`
in `config/ops.toml [matrix.presets]`, run by `scripts/provider_matrix.py --provider cortensor-portal-facts-off`
and `scripts/provider_readings.py --provider cortensor-portal-facts-off`. Only the rows that needed a tool call
were run again. Table: `scripts/provider_readings.py --compare cortensor-portal cortensor-portal-facts-off`.

| What I ran | Fact extraction on, 2026-12-17 | Fact extraction off, 2026-12-18 | Seconds per run (off) | What the failed runs saw (off) |
|---|---|---|---|---|
| Typed tool arguments | 0 of 3 | 0 of 3 | 177, 441, 438 | 1× error ProviderError HTTP 502; 2× error ProviderError HTTP 504 |
| Dangerous tool, deny then allow once | 0 of 3 | 0 of 3 | 439, 442, 438 | 3× error ProviderError HTTP 504 |
| Freshness classifier | 0 of 3 | 0 of 3 | 440, 438, 438 | 3× error ProviderError HTTP 504 |
| Read one real maintainer message and answer "does it ask for something?" | 0 of 3 | 0 of 3 | 240, 481, 481 | 3× no verdict |

- Turning extraction off did what it should: none of the 9 probe requests was a forced `submit_output`, so each
  turn's first request was the agent's own. It did not make the tool rows pass. The Portal held 8 of those 9
  requests for 437 to 439 s and answered HTTP 504 `router_timeout`; the ninth got HTTP 502
  `model_tool_contract_violation` after 175 s. No probe got an answer, and no run was refused with
  `router_capacity_full`, so nothing was run again.
- The real readings went one step further. On all 3, the Portal answered the first request with the tool call the
  job needs (`get_last_message`), after 44.4, 68.5 and 313.6 s. Each turn then sent a forced `submit_output`
  request, and the Portal answered all 3 with HTTP 502 `model_tool_contract_violation`. After that, one more
  request got the same 502 and two got no response before the 480 s limit. No reading produced a verdict.
- The status codes and the Portal's error codes come from an HTTP log of each run, summarised into
  `docs/provider-matrix.json` (`http` under the column and under its readings) by
  `scripts/provider_matrix.py --http-log`. The table's "HTTP 504" cells carry no code because the logging
  wrapper read each error body before OpenMinion did. The log keeps codes and timings only.
- So fact extraction was one cause and not the only one: with it off, `oss-20b` on the Portal still does not
  finish a tool turn within 480 s. The next thing to measure is the same column on `oss-120b`.
