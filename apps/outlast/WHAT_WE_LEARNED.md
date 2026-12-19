# What we learned building on OpenMinion 0.1.27

What worked, what broke, and what should improve, from building a durable-jobs layer (Outlast) and a farm-ledger agent (Farmhand) on the OpenMinion Python SDK and its A2A module, for a network where an answer takes minutes and may not come.

Every claim below names the test, script or record that shows it. The tests and scripts all run offline:

```bash
make canaries                                   # the upstream findings, as tests (a few minutes)
uv run python docs/upstream/repro/<file>.py     # one finding at a time, as a script with printed evidence
```

A canary asserts that a finding still reproduces on the pinned `openminion==0.1.27`. When a release fixes one, its canary fails and says which workaround can go.

Most numbers here come from OpenMinion itself running against a local stand-in model. What is marked **live** comes from Groq and the Cortensor Portal with keys on their free plans, on 2026-12-18 and 19: [docs/results/live-groq.md](docs/results/live-groq.md) and [docs/results/live-portal.md](docs/results/live-portal.md). The live samples are small, because the Portal's free plan allows 100 requests in any two hours. Findings 6 to 8 are the live ones.

## What worked

| Building block | What we did with it | What we saw | Evidence |
| --- | --- | --- | --- |
| `Agent`, typed output | Every model step of both examples; three of the turn types are typed (`output_type=` a pydantic model: `Plan`, `Check`, `ReportDraft`) | Works. JSON wrapped in prose or a code fence is still read; a reply fails validation only when the shape is really wrong | `test_trivial_typed_turn_offline`, `test_an_ordinary_report_is_read_twice_and_recorded_once` |
| Isolated configuration | One `OPENMINION_HOME` per provider, built by `openminion setup --no-chat` | Works, makes no provider request, can be run again on the same folder, and leaves the user's own configuration untouched | `test_the_users_own_openminion_home_is_untouched`, `test_the_key_is_not_written_into_the_home` |
| Offline provider | A real `Agent` against a local OpenAI-compatible stub through the `custom-openai-compatible` preset | Works. The whole test suite and the demo need no key | [outlast/testing/stub_model.py](outlast/testing/stub_model.py) |
| Error types | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` used to decide between "try again", "ask differently" and "give up" | Distinct and dependable enough to drive a retry policy | `test_real_errors_classify`, `test_provider_502_retries_then_done` |
| Turn timeout | `Agent.run(timeout_seconds=...)` | Ends a hung turn on time | `test_the_timeout_given_to_run_is_what_ends_a_slow_turn`, `test_a_turn_that_hangs_is_ended_and_tried_again` |
| Sessions | A new `session_id` per attempt; `session_id`, `run_id` and `thread_id` of each turn stored beside its step | Works; a failed turn leaves nothing behind for the next | `test_turn_ok_records_ids_and_event` |
| A2A direct calls | Outlast's submit, status and cancel are A2A `call`s with idempotency keys, over HTTP with a bearer token, between two processes | Held up. Replays are bound to sender and arguments (the fix of upstream #662 and #670). 3,000 jobs under kills, freezes and link cuts: none lost, none duplicated | [docs/results/chaos-offline.md](docs/results/chaos-offline.md) |
| Tools | A `@tool(min_scope="READ_ONLY")` function given to an `Agent` | Runs without a confirmation, and the agent's own tools replace OpenMinion's eight built-in ones on the wire. It is costly, see below | `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests` |
| Cortensor Portal preset | `openminion setup --provider cortensor-portal` | Exists, sets a 480 s request timeout that suits the Portal's slow tail, and tells the user at setup that requests are not retried | `test_each_preset_keeps_its_own_request_timeout` |
| The Portal, live | One five-turn brief on `oss-20b` through that preset, as a script and as a job | The preset and the key from the environment worked as set up. All 13 answer requests were answered, in 69 to 145 seconds each. The 480 s timeout is above the 437 seconds after which the Portal's gateway gives up, so a request the network drops comes back as its HTTP 504 | [docs/results/live-portal.md](docs/results/live-portal.md) |

## What broke

### 1. A2A background jobs lose work

Five ways, each reproduced offline with a script and a canary. Direct A2A calls do not have these problems; jobs do.

| | What happens | Reproduce | Canary |
| --- | --- | --- | --- |
| U1 | `job_start` with a key already used returns the old job, even with different arguments or from a different sender | `u1_job_key_reuse.py` | `test_b4_job_key_reuse_ignores_arguments_and_sender` |
| U2 | A running job gets no heartbeat. A second runtime on the same store marks it `STALE_JOB` after 300 s and its finished result is thrown away | `u2_no_heartbeat.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` |
| U3 | Read-only `a2actl` commands (`agents list`, `errors`, `trace`, `job status`) run that recovery, so looking at a system can kill its work | `u3_readonly_cli_recovery.py` | same |
| U4 | A job that failed once, or was killed, is final for its key. Retrying returns the failed job and never runs the work again | `u4_failed_job_key_is_final.py` | `test_b1_failed_job_is_permanent_for_its_key`, `test_b2_killed_job_is_never_resumed` |
| U5 | Jobs accepted but still queued when the process dies are never run after a restart: the job's input is not stored | `u5_queued_jobs_lost.py` | `test_b3_queued_jobs_lost_on_kill` |

What it costs, measured: used the plain way (start a job, retry under the same key), stock A2A jobs finished 55.5 % of 3,000 pieces of work under simulated kills, freezes and link cuts; 92 ended wrong and 1,212 failed ([docs/results/chaos-offline.md](docs/results/chaos-offline.md), a simulation). A careful hand-built layer on top of stock jobs did finish all of it, so this is fixable above the SDK, and that is what Outlast is.

What we did: Outlast keeps its own job store and uses A2A only as transport. Submit, status and cancel are direct calls; an A2A job is used only for an optional live view, with a heartbeat thread to keep it from being marked stale.

### 2. On the Cortensor Portal preset the SDK does not retry, and a multi-turn agent pays for it

OpenMinion sends a failed or timed-out request again, up to nine sends in one turn, under the generic OpenAI-compatible and Groq presets. Under the `cortensor-portal` preset it sends it once: `max_retries = 0`, with the reason code `cortensor_portal_no_idempotency` in its source (`modules/llm/providers/bridge.py`, `modules/llm/providers/behavior/constants.py`). That is a deliberate and defensible choice, and `openminion setup` says so.

We did not find the consequence for an agent of several turns in the preset's notes or the documentation we read. Cortensor's public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing. A turn's answer request is sent once, so a five-turn agent written as five `Agent.run` calls finishes about one run in eight on those hourly figures (12.7 %, arithmetic). Measured offline, with a stand-in model failing requests at those hourly rates: the plain script finished 11 of 120 briefs (9.2 %); the same script restarted from the top after each failure finished 113 of 120 and sent 13,576 requests; the same five turns as an Outlast job finished 120 of 120 with 1,790 requests, and no turn needed more than 9 tries. (Restarting from the top is the simplest retry. A script that retries each turn itself would send about as many requests as the job; it would lose its answers when its process stops.) Behind the generic preset, where the SDK's own retries are on, the plain script finished 40 of 40.

**Live, the failure share turned out not to be the share of answers lost.** For the three quarter hours in which our first live brief ran (2026-12-18, 23:00 to 23:45 UTC) the Portal's public statistics count 23 requests, 13 completed and 10 failed. They are exactly our 23, quarter hour for quarter hour. All 13 answer requests were answered, and all 10 failures were the follow-up request of finding 7. The offline figures above put the public failure share on every request, the answer included, so they show what each way does at a given failure rate and are not a forecast of the live Portal. In the public week, 100 of the 137 hours with traffic had between 40 % and 60 % of their requests failed, and those hours hold 2,352 of the 3,076 requests. One request answered and one refused, turn after turn, would look like that; failures that struck requests independently would spread wider. We cannot tell from public data what the week's other requests were, so for the week this is a guess.

What did cost answers live: three of the 13 came back with nothing usable in them, each took 69 to 145 seconds, and during the disruption the Portal reported minutes later, requests ended in a gateway timeout after seven minutes.

Evidence: `test_requests_on_the_wire_when_every_request_is_refused` and `test_requests_on_the_wire_when_every_request_times_out` (nine sends against one), [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md), and for the live part [docs/results/live-portal.md](docs/results/live-portal.md).

What we did: each turn is a checkpointed step of an Outlast job. A failed turn is tried again after a backoff, under a budget; turns that already answered are not run again.

### 3. Agents that start at the same moment break each other, and every agent start leaves two database copies

An agent builds its runtime at its first `run`. That build runs OpenMinion's storage migrations for two of its databases: a full snapshot of each, then Alembic, with no lock (`modules/storage/migrations/runner.py`, the same on `dev`).

- **Together.** When two agents first run at the same time in one process, some runs fail with `RuntimeError: Alembic upgrade failed for module 'policy': 'config'`, one module's upgrade can run with the other module's scripts, a home was once left unusable (`DbIdentityError: application_id mismatch` for every later agent; seen once, in a run whose output we did not keep), and the process can be killed by SIGBUS inside SQLite. A thread pool that runs one agent per job is enough. Our own demo failed this way in 5 of 87 runs before we knew why, each time with the office process killed ([docs/results/demo-repeats.md](docs/results/demo-repeats.md)). Reproduce, offline, in about a minute: `uv run python docs/upstream/repro/u8_concurrent_agent_start.py`. In its recorded run 95 of 320 agent runs failed and one of four processes was killed. Our search of the upstream issues on 2026-12-18 found no report of it; our draft is U8.
- **Alone.** Every agent's first run leaves a copy of `policy.db` and of `authored_tools/store.sqlite` in `.bak` folders, 139,264 bytes together, and nothing removes them. This one is already upstream as #1125. Our three offline measurement runs made 2,847, 3,548 and 4,366 turn attempts and left 396, 494 and 608 MB of snapshots. The whole OpenMinion home grew to 1.08, 1.34 and 1.64 GB, with `telemetry/telemetry.db` the largest file (458 MB in the first) ([home-sizes.json](docs/results/long-brief-offline/home-sizes.json)).

What we did: Outlast builds one OpenMinion runtime at a time and hands it to the agent, using only public names (`APIRuntime.from_config_path(...)`, `Agent(runtime=...)`). The build is held by `outlast.agent_turn.starting()`: a lock inside the process and a file lock in the OpenMinion data folder for other Outlast processes that share the home. The turn then runs outside the lock, so model calls still overlap, and the runtime is closed after the turn. Three threads making 120 real turns all answer (`test_turns_started_from_three_threads_at_once_all_answer`); the same pattern without the lock is the reproduction, where 95 of 320 runs failed. The demo then ran 100 times without a failure, and 30 more times after the change to the public route ([docs/results/demo-repeats.md](docs/results/demo-repeats.md)).

We also tried the fix we propose upstream, one lock around `MigrationRunner.migrate`, on the pinned release without changing the package (`uv run python docs/upstream/repro/u8_concurrent_agent_start.py --with-lock`). In three runs of it (1,600 agent runs) none failed in Alembic, no process was killed and no home was left unusable. Eight runs still failed in places that lock does not cover: five with `sqlite3.IntegrityError: UNIQUE constraint failed: migrations.version` from the session store's own migration record (`modules/session/storage/store.py:554`), and three with `sqlite3.OperationalError: database is locked` while a new connection was set up. These are separate, rarer races inside an agent's first turn in a new home. Outlast's own lock does not cover them either: the turn fails, and the worker tries it again ([the saved outputs](docs/upstream/repro/u8-output-with-lock-traced.txt)). Outlast does not delete the snapshots, because they are OpenMinion's files; [the runbook](docs/runbooks/live.md) has the command.

Evidence: `test_u8_agents_first_running_at_the_same_moment_break_each_other`, `test_u8_every_agents_first_run_leaves_two_database_snapshots`, `test_turns_started_from_three_threads_at_once_all_answer`, the tests in [tests/unit/test_turn_start.py](tests/unit/test_turn_start.py), `test_u8_with_one_lock_around_the_migrations_the_migration_failures_are_gone`, [docs/upstream/U8-concurrent-agent-start.md](docs/upstream/U8-concurrent-agent-start.md).

### 4. One turn is several model requests, and one tool call makes it eight

Counted on the wire with a relay, lean settings in brackets:

| Turn | Model requests |
| --- | ---: |
| answer in plain text | 3 (2) |
| answer through OpenMinion's `respond` call | 2 (1) |
| answer after one call to a READ_ONLY tool | 8 |

The extra requests are OpenMinion's own: fact extraction for messages of 8 characters or more, a freshness classifier when the answer does not come through `respond`, and after a tool call two more answer requests, a finalization status, a satisfaction verdict and a final-answer request. Fact extraction can be switched off (`brain.auto_fact_extraction.enabled = false`, our "lean" profile). We found no switch for the freshness classifier. Only the answer request decides whether a turn fails: a refused classifier request does not.

On a provider where nothing is retried, every request of a turn is one more chance to lose it, and live on the Portal each one took 69 to 145 seconds. Eight in a row would take ten to twenty minutes when all goes well. So Farmhand's two readers have no tools, and what a reader would have looked up (pens, usual prices, known customers) is checked by code after the reading.

Evidence: `test_requests_per_turn_default_against_lean`, `test_a_refused_classifier_request_does_not_fail_the_turn`, `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests`, [docs/upstream/issue-777-evidence.md](docs/upstream/issue-777-evidence.md) (upstream issue #777 already tracks requests per turn).

### 5. `output_type` does not send its schema to the model

`Agent(output_type=Model)` validates the reply against the model but never shows the model the schema, so the instructions must describe the shape by hand, and a model can keep returning a shape that fails. Already reported upstream as #853.

Evidence: `test_output_type_schema_is_never_sent_to_the_model`. What we did: the shape is written into the instructions and again as the last line of every typed message. Live, the instructions alone were not enough. With the five kinds of farm event and their fields in the instructions, and only `{"events": [{"kind": ..., ...}]}` in the message, the Portal's `oss-20b` gave a right reading under names of its own: `feeding`, `selling`, `crate`, `price_per_crate` ([the page](docs/results/live-portal.md)). The instructions sit inside OpenMinion's own system text, and what the model follows is the end of the message. The message now ends with every kind and its fields. A reply that OpenMinion refuses for its shape is read at once by a lenient reader (finding 6). After two replies of a step that could not be read at all, an untyped agent is asked instead (`test_third_validation_failure_uses_fallback`).

### 6. Live: the answer comes back inside OpenMinion's own envelope

OpenMinion asks the model to answer by calling its `respond(answer, freshness)` tool, and takes the answer only from that tool call. On the Portal, `oss-20b` wrote those arguments as its visible reply in five of the six plan replies we kept: `{"answer": "...", "freshness": "local_only"}`. Three things follow, and each reproduces offline:

- **The whole object is handed back as the answer.** `result.text` is the JSON, and the run reports success. Already upstream as #1219, seen there on another model in 3 of 48 turns.
- **The turn pays for a second request.** No `respond` call arrived, so the follow-up of finding 7 is sent as well.
- **A typed turn checks the envelope, not the answer inside it.** With a required field in the type, `AgentOutputValidationError` (upstream #1168 has this for the `tool_calls` form). When every field of the type has a default, the envelope validates: pydantic ignores the unknown keys `answer` and `freshness`, and the turn returns **a valid, empty value with no error**. We did not find this last case upstream. Our farm reader's type was such a type. With it, the office would have turned a correctly read report away as "no farm event in the message".

Reproduce, offline, in seconds: `uv run python docs/upstream/repro/issue1219_respond_arguments_as_text.py` ([output](docs/upstream/repro/issue1219-output.txt)). Evidence: `test_respond_arguments_written_as_text_come_back_as_the_whole_answer`, `test_a_typed_turn_checks_the_envelope_and_not_the_answer_inside_it`, `test_a_type_whose_fields_all_have_defaults_takes_the_envelope_for_an_empty_value`, the model's replies word for word in [portal_replies.json](tests/examples/portal_replies.json), and [docs/results/live-portal.md](docs/results/live-portal.md). The sample is six replies to one kind of turn; turns that asked for prose were answered in prose.

What we did: Outlast opens the envelope itself (`answer_of` and `json_candidates` in [outlast/agent_turn.py](outlast/agent_turn.py)): an object that has `answer` and no key but `answer` and `freshness`. The reply OpenMinion refused is on its error as `raw_text`, so the lenient reader reads it in the same attempt, with no further request (`test_a_reply_refused_for_its_shape_is_read_by_the_lenient_reader_in_the_same_attempt`). The farm reader's type now forbids unknown fields and requires its events (`test_an_object_without_a_list_of_events_is_not_a_report_that_states_nothing`).

### 7. Live: the follow-up request OpenMinion adds failed on every turn on the Portal

When an answer does not arrive through `respond`, OpenMinion sends a second request that forces a call of `submit_output`, to classify how fresh the answer has to be (upstream #635; a setting to skip it was asked for in #1277). In the pilot the Portal answered all 10 of them with HTTP 502, after 45 to 75 seconds each. The notes OpenMinion kept give two reasons: nine times `Model tool arguments do not match the advertised schema.` and once `Model response did not contain the required tool call.` Sent again by hand, the request got the first, with the code `model_tool_contract_violation` ([record](docs/results/live-portal/probe/classify_reply_502.json)), while a forced tool call of our own with one string field was answered properly in 25.6 seconds ([record](docs/results/live-portal/probe/small_reply_200.json)). So the Portal checks the model's tool arguments against the schema the request declares, forced tool calls as such work, and what fails is what `oss-20b` writes for this one schema. Upstream #718 reports the same request refused by Groq, for the same reason.

OpenMinion carries on without the classification, so the turn is not lost (`test_a_refused_classifier_request_does_not_fail_the_turn` shows that offline). The cost is elsewhere: the Portal's free plan allows 100 requests in two hours and counts the ones that fail, so 10 of the pilot's 23 requests went to a request that never once succeeded, and each of those turns took 45 to 75 seconds longer. We found no setting that turns it off. The request itself is in [classify_request.json](docs/results/live-portal/probe/classify_request.json).

### 8. Live: one turn is about 45,000 bytes, and a refused request is sent nine times

For an agent with 23 characters of instructions and no tools of its own, OpenMinion sent 44,788 bytes for the answer request: 18,139 characters of system text and eight tool definitions of its own, 26,002 bytes ([request_size.py](docs/upstream/repro/request_size.py), offline). Groq's free plan allows 8,000 tokens a minute. It refused all 57 answer requests of our brief, 45,143 to 45,555 bytes each, with HTTP 413. OpenMinion sent the refused request nine times for one turn, because it treats every status but 401, 403, 408, 429 and 504 like a 500 (`test_a_request_refused_as_too_large_is_sent_nine_times`). Record: [docs/results/live-groq.md](docs/results/live-groq.md).

What we did: nothing can make the request smaller from outside. Outlast had a fault of its own here, in the list at the end.

### 9. Smaller things

- `runtime.brain_turn_timeout_seconds` in the configuration did not end a slow turn in our test; the `timeout_seconds` argument of `Agent.run` did (`test_the_timeout_given_to_run_is_what_ends_a_slow_turn`).
- A plain reply's text starts with the speaker prefix `openminion: `, which an application has to strip (`test_a_plain_answer_comes_back_with_a_speaker_prefix`).
- A2A has no read-only message type. Reading another agent's state is a `call` with a fresh idempotency key, each read leaves a stored row, and the rows are never pruned. Outlast replaces the A2A state file at start when it is larger than 64 MiB (`u6_reads_leave_rows.py`, `test_u6_every_read_leaves_a_stored_row_that_nothing_removes`).
- The A2A Python module is not on OpenMinion's list of supported imports. Outlast's library keeps every use of it in one file, [outlast/a2a_adapter.py](outlast/a2a_adapter.py); the benchmark's stock arms use it directly, to be measured against ([outlast/chaos/baseline.py](outlast/chaos/baseline.py)).
- A provider's error text is kept as it came. When a stand-in provider answered 401 and repeated the key in its error body, the key was in the message of the `ProviderError` (`AUTH_ERROR: ... (openai auth failed: Incorrect API key provided: <key>)`) and, after one turn, in two of OpenMinion's own files: `state/openminion.db` and `state/brain/sessions.db` in the home. The same under the `cortensor-portal` and `groq` presets. Neither Groq nor the Portal does that: asked with a made-up key on 2026-12-19, both answered 401 without repeating it ([wrong-key.json](docs/results/live-portal/probe/wrong-key.json)). An early version of Outlast copied that message into its job store. It now removes the value of every environment variable named like a secret from an error text before storing it, and before cutting it to length ([outlast/redact.py](outlast/redact.py)). It does not touch OpenMinion's files, so a home that has seen such an error should be treated as holding the key (`test_the_key_stays_out_of_outlasts_files_and_openminion_keeps_it_in_its_own`).
- Live: three of the pilot's 13 answers were HTTP 200 with nothing usable in them, and OpenMinion raised `EMPTY_PROVIDER_RESPONSE`. A request that succeeds on the wire is not yet an answer.
- Live: the Portal's gateway gives up on a request after about 437 seconds, with HTTP 504 and `"code":"router_timeout"`. During the disruption of 2026-12-19 two requests sent by hand, one of them 429 bytes long, got the same ([small_reply.json](docs/results/live-portal/probe/small_reply.json)).

## What should improve

For OpenMinion:

1. **A2A jobs**, in this order: bind job replays to sender and arguments as #670 did for calls (U1); heartbeat a running job (U2); run stale-job recovery only in `serve`, never in a read-only command (U3); say in the docs what a failed key means and whether a retry may run the work again (U4); store the job's input so that queued jobs survive a restart (U5); add a read-only message type (U6). Drafts with reproductions are in [docs/upstream/](docs/upstream), listed in [UPSTREAM.md](UPSTREAM.md). None has been filed yet.
2. **Say what the Portal preset means for multi-turn agents**, next to where it says retries are off: with no retry, five turns in a row finish with the fifth power of the request success rate, which is one time in 32 at a flat 50 % and about one in eight on the Portal's own hourly figures for that week, and the retrying has to be done by the application.
3. **A retry that does not repeat a turn.** The SDK cannot safely resend a Portal request, and the application can only repeat the whole turn. A per-turn checkpoint in the SDK, or a way to resume a turn from its last completed request, would close that gap for everyone.
4. **Fewer requests per turn, and a way to see and set them.** A documented switch for the freshness classifier (#1277), and the cost of a tool call (eight requests) in the docs. On the Portal that classifier failed 10 times in 10 and still cost a request each time (finding 7): a request that keeps being refused for its arguments could be skipped for the rest of the session. Sending the `output_type` schema to the model (#853) would also remove a class of validation retries.
5. **One place for the turn timeout**, or a note that the configuration value does not bound `Agent.run`.
6. **Storage at agent start.** A lock around the migrations so that two agents can start together (U8; we tried it, see finding 3); no snapshot when the schema is already at head (#1125); and a size limit or a pruning command for `telemetry.db` and the `.bak` folders, which here grew by about 380 KB per agent turn.
7. **Keep credentials out of stored error text.** Remove the configured key from a provider's error text before it is raised or written to the session and state databases.
8. **Say what happens when the model writes the `respond` arguments as text** (#1219, #1168). On the Portal's `oss-20b` that was five plan replies in six. Until the brain reads it, a line next to `output_type` would spare others our fault: a type whose fields all have defaults can validate a reply that is not the answer, and `extra="forbid"` or one required field prevents it.
9. **A smaller answer request.** Eight control-tool definitions, 26,002 bytes, go out with every turn of an agent that has no tools. That is more than half of the request, and it is what puts a turn over Groq's free plan.
10. **Do not send again what the provider refused for what it is.** A 413, like a 400 or a 422, will be refused the ninth time as it was the first.

For the Cortensor Portal:

11. **Idempotency keys on the Portal API.** The SDK's stated reason for not retrying is that the Portal has none. With them, the SDK's ordinary retries could be turned on, and the offline run behind the generic preset shows what that would be worth: every five-turn script finished ([docs/results/long-brief-offline.md](docs/results/long-brief-offline.md)).
12. **Failure causes in the public statistics.** The summary says how many requests failed in an hour, not why. In the three quarter hours of our first live brief every failure it counted was one request of the SDK's own, refused for its arguments, while every answer was served: a network working as it should looked 43 % broken. The status page's timeline even lists a service disruption for the quarter hour from 23:15 UTC, whose twelve requests were all ours ([the page](docs/results/live-portal.md)). A split by status code, or by whether the request forced a tool call, would show that. It would also have kept us from designing an experiment around the wrong number. The status line did help: it said `Partial service disruption` while our requests were timing out.
13. **The plan's allowance in the documentation.** We found the numbers (100 requests in any 2 hours, 1,000 in any 7 days, failed requests count) only in the text of the Portal's web app. An agent that makes two requests a turn has 50 turns in two hours.
14. **Do not count a request the network dropped.** A request that ends in the gateway's own `router_timeout` after 437 seconds still uses up one of the 100.
15. **Say what was wrong with a tool call, and do not call it a 502.** `model_tool_contract_violation` names no argument and does not return what the model wrote, so a client can neither repair the call nor report it usefully. Groq returns the failed generation in the same case. As a 502 it looks like a fault of the network, to the client and in the public statistics alike.

## Building blocks, one by one

Every OpenMinion building block this build touched, with how it was exercised, what we saw, the bug or rough edge it showed and the test that shows it, is in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md), together with the ones we did not exercise and why. How one piece of work passes through the SDK is in [SDK_WORKFLOW.md](SDK_WORKFLOW.md).

## Mistakes of ours worth knowing

- The first full benchmark ran at 600 times real time. OpenMinion's stale-job limit is counted in real seconds, so the stock arms were given twice their real allowance and looked slower than they are. The published run uses 300 times, which makes the limit the shipped 300 seconds.
- An early version of the benchmark compared Outlast only with the plain use of stock jobs. That flattered Outlast. The published one adds a careful hand-built layer on stock jobs, which matches Outlast on correctness; against it, Outlast's measured edge is 20 % fewer model requests and a 38 % shorter 95th-percentile time to record.
- The demo's office ran two agents at once from its first version, and it passed every time we ran it. The first CI run on Linux stalled, with a dead office process and no traceback. The demo now starts the office with fault tracebacks on and says what each part was doing when a wait gives up; that is how finding 3 was found.
- We first assumed every request of a turn had to succeed for the turn to succeed, and predicted that almost no five-turn script would finish. Measuring showed that only the answer request decides, which is where "one in eight" comes from.
- We then read the Portal's public failure share as the share of answers lost, and built the offline replay and this project's first headline on it. The first live brief showed otherwise (finding 2): in the three quarter hours it ran in, every failure the Portal counted was OpenMinion's own follow-up request. The offline tables stand as what they are, behaviour at a given failure rate. The headline was changed.
- Our first fix for finding 3 called a private method of `Agent`, against our own rule, and the test meant to catch that looked only at imports. A review found it. The fix now uses the public `APIRuntime`, and the test looks at attribute names in the library and the examples.
- A report that honestly left out a detail, such as a sale with no price, was asked for again up to 60 times and then left dead. It is now refused with what is missing after three readings (`test_a_report_that_leaves_out_a_detail_is_refused_with_what_is_missing`).
- Live, Groq: Outlast tried a turn again that the provider had refused as too large, five whole attempts of nine requests each, until the run was stopped by hand. A request refused for what it is (400, 404, 405, 413, 414, 415, 422) now ends the job at its first attempt (`test_a_refused_request_ends_the_job_at_its_first_attempt`).
- Live, Portal: the model thought aloud and sketched the shape it meant to use, `{"title": "...", "sections": ["...", "...", "..."]}`, before giving its plan. Our lenient reader took the first JSON object it could read, and the job wrote three sections under the heading `...`. The store said four of five turns done and held nothing anyone could use. Placeholders are now refused and every object in a reply is tried (`test_a_sketch_of_the_shape_is_not_taken_for_the_plan`).
- Live, Portal: our farm reader's type accepted OpenMinion's envelope as a report with no events (finding 6). Offline it had never met one, because our stand-in model always answered in the bare shape we asked for. The tests now answer in the envelope too (`test_a_reading_written_as_openminions_respond_arguments_is_read_at_the_first_try`).
- Live, Portal: in the first comparison the plain script had a stricter reader than the job, which would have flattered the job. Both now read a refused reply with the same reader, so the two differ only in retries and checkpoints (`test_answers_written_as_openminions_respond_arguments_are_read_in_both_ways`).
- Live, Portal: the farm reader's message named none of the kinds and fields it wanted, only the instructions did, and the first reading came back right in every number and wrong in its names. The reader refused it, which is what it is for, and the turn was lost. The example in the instructions was also, by oversight, the answer to the first fixture's first event. The message now ends with the kinds and fields, and a test keeps the example off the fixtures (`test_the_message_names_every_kind_and_field_after_the_report`, `test_no_example_a_reader_is_shown_is_the_reading_of_a_fixture`).
- Live, Portal: the farm-message measurement wrote `no_answer` for good when four tries timed out, so an outage would have been scored as the reader's. A later run of the same command now reads those messages again (`test_a_message_that_got_no_answer_is_read_again_by_a_later_run`).
- Live: the laptop that ran the live runs ran its battery out and slept for 3 hours 31 minutes in the middle of them. `caffeinate -i` keeps a Mac from idle sleep, not from the sleep an empty battery forces. The job went on from its saved turns after the wake and finished its brief half an hour later, which is what it is for, but the time was lost, and the farm-message run wrote eight `no_answer` rows that were ours. The runbook now says to stay on mains power.
- None of the six live faults was found by a test. All were found by reading what a live run had stored, before trusting its numbers. The model's real replies are now test fixtures.
