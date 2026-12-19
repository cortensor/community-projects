# Cortensor Portal, live

Runs against Cortensor's Portal (`https://api.cortensor.app/v1`) with a key on its free plan, OpenMinion 0.1.27, 2026-12-18 and 2026-12-19 UTC. Live. This page has the pilot, what the Portal's own statistics say about the same minutes, the faults the pilot found, what was changed, and the first full run, which was stopped.

## The pilot: one brief on `oss-20b`

2026-12-18, 23:11 to 23:42 UTC, code at commit `d4aac56`. A turn could be tried 4 times in the job.

| | Plain script | Outlast job |
| --- | ---: | ---: |
| Briefs finished | 0 of 1 | 0 of 1 |
| Turn attempts | 1 | 12 |
| Turns kept | 0 of 5 | 4 of 5 |
| Model requests | 2 | 21 |
| Ended by | a reply refused for its shape, at the first turn | the check turn, after its 4 attempts |

Neither way finished the brief, and the job's four kept turns are worth less than they look: see "A fault of ours" below.

### What the Portal did with the requests

From [relay.jsonl](live-portal/pilot/relay.jsonl): one line per request, with no text and no key.

| Request | Sent | HTTP 200 | HTTP 502 | Seconds each |
| --- | ---: | ---: | ---: | --- |
| The turn's answer | 13 | 13 | 0 | 68.7 to 145.0, median 89.6 |
| OpenMinion's follow-up classification | 10 | 0 | 10 | 45.5 to 74.9, median 53.4 |

- **Every answer request was answered.** Each was 43,819 to 52,267 bytes, nearly all of it OpenMinion's own system text and tool definitions ([live-groq.md](live-groq.md) has the breakdown).
- **Every follow-up request failed.** When an answer does not arrive through OpenMinion's `respond` tool call, OpenMinion 0.1.27 sends a second request that forces a call of `submit_output`, to classify how fresh the answer needs to be (upstream #635; #718 reports the same request refused by Groq). No setting turns it off. The Portal answered each one with HTTP 502. Nine of the ten replies were 203 bytes long and one was 179 bytes, and the notes OpenMinion kept give two reasons in the same proportion: `Model tool arguments do not match the advertised schema.` and `Model response did not contain the required tool call.` ([classifier_notes.json](live-portal/pilot/classifier_notes.json)). OpenMinion carries on without the classification, so the turn is not lost. The cost is one request of the plan's allowance and 45 to 75 seconds, on every turn, for nothing. The request OpenMinion builds is in [classify_request.json](live-portal/probe/classify_request.json).
- **The refusal is the Portal checking the model's tool arguments, and it does not say what was wrong.** Sent again by hand on 2026-12-19 at 01:05 UTC, the same request was refused after 49.5 seconds with `{"error":{"message":"Model tool arguments do not match the advertised schema.","type":"server_error","param":"choices[0].message.tool_calls[0].function.arguments","code":"model_tool_contract_violation"}}` ([record](live-portal/probe/classify_reply_502.json)). It is 203 bytes long, as nine of the pilot's ten were. The reply names no argument and does not hold what the model wrote, so a client cannot repair it. A forced tool call of our own with one string field was answered in 25.6 seconds with a proper call ([record](live-portal/probe/small_reply_200.json)). So forced tool calls work on the Portal. What fails is what `oss-20b` writes for the schema of this one request.
- **Which part of the schema the model gets wrong is still open.** Three variants of the request, changed only in the schema (the two enums written in place, the enums as plain strings, any object accepted), were sent between 01:08 and 01:23 UTC. All three timed out after 437.6 to 441.5 seconds, in the disruption described below, and told us nothing ([schema-variants](live-portal/probe/schema-variants/)).
- **Three of the 13 answers were HTTP 200 and still no answer.** OpenMinion raised `EMPTY_PROVIDER_RESPONSE: Provider returned no usable entry response after configured retries`.

### The Portal's own count of the same time

Cortensor publishes how many requests the Portal handled in each quarter hour; it needs no key ([snapshot](live-portal/portal-status-2026-12-19T0037Z.json)). Beside it, our relay's record, each request counted in the quarter hour in which it ended:

| Quarter hour from (UTC) | The Portal's count: all, completed, failed | Our pilot: all, HTTP 200, HTTP 502 |
| --- | --- | --- |
| 23:00 | 2, 1, 1 | 2, 1, 1 |
| 23:15 | 12, 7, 5 | 12, 7, 5 |
| 23:30 | 9, 5, 4 | 9, 5, 4 |

- **The pilot was all the traffic the Portal counted in that time**, and the two records agree request for request.
- **The Portal's statistics show 10 of 23 requests failed, 43 %, and not one of them was an answer lost.** All ten were the follow-up request, which OpenMinion sends and the Portal refuses. We had read the public failure share as the share of answers that do not come, and built our offline replay on it. For these three quarter hours it was nothing of the kind.
- **The Portal's status page lists a disruption for the middle quarter hour.** The same snapshot's timeline has an availability event from 23:15 to 23:30 UTC, `A subset of requests failed or timed out during this window.`, and a latency event for the same quarter hour. The twelve requests the Portal counts there are ours: seven answers, served in 68.7 to 99.6 seconds, and five follow-up requests, refused after 45.5 to 74.9 seconds. One agent on a free key, sending what OpenMinion sends, was enough for the public page to report a disruption.
- A guess about the week, no more: in the public statistics for the week to 2026-12-17, 100 of the 137 hours with traffic had between 40 % and 60 % of their requests failed, and those hours hold 2,352 of the 3,076 requests ([the file](../../research/portal-stats-7d-2026-12-17.json)). One request answered and one refused, turn after turn, would look like that. We cannot tell from public data what those requests were.

### What the model replied

Seven replies are kept word for word in [portal_replies.json](../../tests/examples/portal_replies.json), four plan replies and one check reply from the pilot and two plan replies from the run after it. The tests read them.

- **Five of the six plan replies were the arguments of OpenMinion's `respond` tool call, written as the visible reply**: `{"answer": "...", "freshness": "local_only"}`. OpenMinion takes those arguments only from a tool call. Written as text, the whole object is handed back as the answer (upstream #1219), and an agent with an `output_type` refuses it. It reproduces offline: [the script](../upstream/repro/issue1219_respond_arguments_as_text.py) and [its output](../upstream/repro/issue1219-output.txt). The plan was inside each time: twice as JSON, three times as a title line and a list.
- One plan reply was a stray thought: `We just need direct response.`
- All three replies to the check turn were the brief written out again, with no verdict.

## A fault of ours, found in the pilot's record

The fourth plan reply thought aloud, sketched the shape it meant to use, `{"title": "...", "sections": ["...", "...", "..."]}`, and then gave the plan. Our lenient reader took the first JSON object it could read, and that was the sketch. The job kept a plan whose title and three headings were `...`, and had three sections written under that heading ([steps.json](live-portal/pilot/steps.json)). The store says 4 of 5 turns done. It does not hold a brief anyone could use.

## What was changed (commit `4afe5a1`)

| What the pilot showed | The change | Test |
| --- | --- | --- |
| The answer is inside OpenMinion's own envelope | `outlast.agent_turn` opens it: `json_candidates`, `answer_of`, `extract_json` | `test_the_answer_envelope_is_opened` |
| A refused reply cost two more attempts before the lenient reader saw one | The reply OpenMinion refused is on its error as `raw_text`. It is read in the same attempt, with no further request | `test_a_reply_refused_for_its_shape_is_read_by_the_lenient_reader_in_the_same_attempt` |
| A sketch was taken for the plan | Placeholders are refused, and every object in the reply is tried, not only the first | `test_a_sketch_of_the_shape_is_not_taken_for_the_plan` |
| Plans came as a title line and a list | They are read as plans | `test_the_plans_oss_20b_gave_on_the_portal_are_read` |
| The check turn wrote the brief again | The message ends with the shape of the reply and says not to write the brief again | `test_the_check_is_told_after_the_brief_not_to_write_it_again` |
| The plain script had a stricter reader than the job | Both read a refused reply with the same reader, so the two ways differ only in retries and checkpoints | `test_answers_written_as_openminions_respond_arguments_are_read_in_both_ways` |
| In the farm example, the envelope validated as a report with no events | A reading must give its events and nothing else at the top, and the reader opens the envelope | `test_an_object_without_a_list_of_events_is_not_a_report_that_states_nothing` |

The last row is the one that would have cost most. With the old code the farm office turned a correctly read report away as "no farm event in the message", and the accuracy measurement scored every answer in the envelope as a wrong reading: `test_readings_written_as_openminions_respond_arguments_are_measured_as_readings` failed with 0 of 4 read exactly before the change.

## The first full run, stopped

Started 2026-12-18 23:42 UTC from commit `636a97c` (the pilot's code, with requests paced to the plan's allowance) and stopped by hand at 00:15 UTC, once the replies above had been read. In those 33 minutes:

| Run | Requests | HTTP 200 | HTTP 502 | HTTP 504 | Cut off by the stop |
| --- | ---: | ---: | ---: | ---: | ---: |
| Briefs on `oss-20b` | 7 | 3 | 1 | 2 | 1 |
| Briefs on `gemma4` | 2 | 0 | 0 | 1 | 1 |
| The 30 farm messages | 2 | 0 | 0 | 1 | 1 |

- The three answers that came took 246.4 to 296.1 seconds, about three times as long as in the pilot.
- The four 504s came after 436.9 to 438.9 seconds each. Two requests sent by hand, one of them 429 bytes long, got the same after 438 seconds: `{"error":{"message":"Router pool timed out.","type":"server_error","param":null,"code":"router_timeout"}}` ([small_reply.json](live-portal/probe/small_reply.json)).
- The Portal's own public status said `Partial service disruption`, active since 23:45 UTC, three minutes after this run began ([snapshot](live-portal/portal-status-2026-12-19T0037Z.json)). For the quarter hour from 00:15 UTC it counts 63 requests on the whole Portal, 61 of them failed.
- Nothing is concluded from this run about how the two ways compare. One brief was started, and its replies were read by code the pilot had shown to be wrong. The records are in [first-run-stopped](live-portal/first-run-stopped/oss-20b-relay.jsonl).

## `gemma4`: no room

2026-12-19, 01:07 UTC, one brief, code at commit `4afe5a1`, a turn could be tried 4 times. The Portal refused all five answer requests within 4.2 to 6.2 seconds each, with HTTP 503 and `Router capacity is temporarily full. Please retry shortly.` Neither way got a first answer, and the job had used its four attempts after 46 seconds. Nothing is known yet about how `gemma4` replies. Records: [relay.jsonl](live-portal/gemma4-pilot/relay.jsonl), [report.md](live-portal/gemma4-pilot/report.md), and the error text the job kept, [last_error.json](live-portal/gemma4-pilot/last_error.json).

That is a fault that passes, and four attempts in 46 seconds is not a fair try at waiting it out: by default a turn may be tried 60 times, with waits that grow to five minutes.

## The 30 farm messages: first run, stopped

Started 2026-12-19 00:41 UTC from commit `4afe5a1` and stopped by hand at 01:29 UTC, in the Portal's disruption. From [relay.jsonl](live-portal/accuracy-first-stopped/relay.jsonl) and [rows.jsonl](live-portal/accuracy-first-stopped/rows.jsonl):

| Request | Ended | HTTP 200 | HTTP 504 | Seconds |
| --- | ---: | ---: | ---: | --- |
| The turn's answer | 6 | 1 | 5 | 139.0 answered; 437.3 to 439.2 timed out |
| OpenMinion's follow-up classification | 1 | 0 | 1 | 437.1 |

- **One answer came in 47 minutes, and it was a right reading that our reader refused.** For `12 birds die for pen 3, we use 4 bag feed, sell 20 crate 4800 each` the model wrote `{"events":[{"kind":"mortality","pen":3,"count":12},{"kind":"feeding","pen":null,"count":4},{"kind":"selling","crate":20,"price_per_crate":4800}]}` ([portal_readings.json](../../tests/examples/portal_readings.json)). Every number is right. Two kinds and two field names are the model's own, `feeding`, `selling`, `crate` and `price_per_crate`, and the bags of feed stand under `count`.
- **That is a fault in our prompt.** The agent's instructions list the five kinds and their fields, and OpenMinion sends them inside its own system text, which is most of a request of 43,879 bytes. The message, the last thing the model reads, said only `{"events": [{"kind": ..., ...}]}`. The one event that came out in our names is the one the instructions gave as their example. By our oversight that example was also the answer to this message's first event.
- **The reader did what it should.** It refused the reading and did not guess which field a number belongs to: in a ledger that is the whole question (`test_a_reading_in_kinds_and_field_names_of_the_models_own_is_refused_not_guessed_at`). The turn was lost, the other three tries timed out, and the row says `no_answer`. The second message had two timeouts when the run was stopped.

Changed in commit `97959fe`, each with a test:

- The message ends with every kind and its fields, after the report (`test_the_message_names_every_kind_and_field_after_the_report`).
- The example in the instructions is one that no fixture states (`test_no_example_a_reader_is_shown_is_the_reading_of_a_fixture`).
- A message that got no answer is read again by a later run of the same command, so that an outage is not scored as the reader's, and `--tries` sets the tries in one run (`test_a_message_that_got_no_answer_is_read_again_by_a_later_run`).

The run was started again from that commit, into a new folder. Each pass waits until the brief run beside it has seen an answer within the last 20 minutes, so that the outage is waited out and not measured.

## Runs with the changed code

Taken from the run folders on 2026-12-19 while the runs were still going: the `oss-20b` brief run at 06:38 UTC, the others at 06:16 UTC. **One brief is finished.** The job saved all five turns of the first `oss-20b` brief and wrote it at 06:36:30 UTC. Nothing else is finished: the other five briefs had not been begun, `gemma4` had given no reply, and one of the 30 farm messages had been read. One brief is not a rate, and no rate is worked out here. Six briefs on `oss-20b` were started at 00:41 UTC from commit `4afe5a1`, and one brief on `gemma4` at 01:11 UTC. The records: [briefs-oss-20b](live-portal/briefs-oss-20b/), [brief-gemma4-2](live-portal/brief-gemma4-2/), [accuracy-second-stopped](live-portal/accuracy-second-stopped/), [accuracy-third](live-portal/accuracy-third/).

**The limits were raised in the outage.** The two brief runs began with limits of ours, 12 and 16 tries a turn, set to save requests of the plan's allowance. From about 01:05 UTC every request timed out. At 01:42 UTC both runs were stopped by hand and continued from their job stores with the library's default of 60 tries a turn: the smaller limits would have ended the jobs while the Portal was still down. The `oss-20b` job had its plan saved from 01:05 UTC and kept it across the stop; the worker that took the job over went on with the next turn. The plain script has no such limit to raise: it ends at its first failed turn.

**Our own machine slept.** The laptop that ran everything ran its battery out. Its power log has "Entering Sleep state due to 'Low Power Sleep'" at 02:34:09 UTC, with the charge at 1 %, and a wake at 06:05:34 UTC ([machine-sleep.json](live-portal/machine-sleep.json)). Nothing was sent in those 3 hours 31 minutes. That is an outage of ours, not the Portal's. From 02:23 UTC, in the minutes before the sleep, the relay could not open a connection at all (`ConnectError`): no reply came from the Portal, and we count those lines as ours too.

### The brief on `oss-20b`

The job, `brief-001`, was accepted at 00:45:55 UTC and was done at 06:36:30 UTC, 5 hours 50 minutes later: 5 of 5 turns saved in 24 tries, and the brief written once ([steps.json](live-portal/briefs-oss-20b/steps.json), [results.jsonl](live-portal/briefs-oss-20b/results.jsonl)). For 3 hours 31 minutes of that time our machine was asleep. When the records were taken, the second of the six briefs had no record yet.

| Turn | State | Tries | Saved (UTC) |
|---|---|---:|---|
| plan | done | 3 | 01:05:27 |
| section_1 | done | 8 | 02:04:50 |
| section_2 | done | 8 | 06:11:31 |
| section_3 | done | 4 | 06:26:30 |
| check | done | 1 | 06:36:30 |
| save | done | 1 | 06:36:30 |

`save` is the step that writes the brief. It asks the model nothing.

Its own log has 97 events ([events.jsonl](live-portal/briefs-oss-20b/events.jsonl)). Of the 24 tries of a model turn it started, 17 were ended by a provider error, 1 was lost with the worker that was stopped, 1 gave an answer our own check refused, and 5 were kept. Three things got in its way, and each time it went on from the last saved turn:

- **The Portal's outage.** The six requests for section 1 that the relay recorded between 01:05 and 01:50 UTC all timed out (HTTP 504 after 437.4 to 439.6 seconds). The next, at 02:01:53 UTC, was answered in 90.5 seconds.
- **The stop at 01:42 UTC.** The store's log has `lease_voided`, `duplicate_submit` and `claimed` at 01:42:38 UTC. One try of section 1 was in flight and was lost with the worker that was stopped. The worker that took the job over started with section 1. The plan was not asked for again: no try of `plan` starts after 01:05:27 UTC.
- **Our machine's sleep.** The eighth try of section 2 began at 02:31:28 UTC, three minutes before the machine slept. Its request went out at 06:08:24 UTC, after the wake, and was answered in 121.1 seconds. The turn was saved at 06:11:31 UTC. The job was not started again for this, and neither saved turn was asked for again.

**The rest of the brief came in the half hour after the wake.** Section 3 took four tries. Two replies had no answer in them (below). The third was an answer of 15 words, and our own check refused it, because a section must have at least 30 (`OutputInvalid` at 06:23:19 UTC, after a turn of 560.7 seconds; [refused_answer.json](live-portal/briefs-oss-20b/refused_answer.json)); the job asked again. The fourth passed and was saved at 06:26:30 UTC. The check turn passed on its first try and was saved at 06:36:30 UTC. That turn took 600.0 seconds, 437.5 of them waiting for OpenMinion's follow-up request to time out. The brief was written in the same second, once: `effect_applied` is in the log one time. No turn was begun again after it had been saved.

What it saved is prose. Section 1 begins: "Optimal daily exposure hinges on a 16‑to‑18‑hour daylight regime, mimicking long summer days."

**The plain script** made one request, at 00:41:43 UTC. The Portal answered it with HTTP 200 after 252.4 seconds, a reply of 569 bytes. OpenMinion found no usable answer in it and ended the turn with `EMPTY_PROVIDER_RESPONSE`. The script ended there: 0 turns kept, 1 try, 253.1 seconds ([results.jsonl](live-portal/briefs-oss-20b/results.jsonl)). On the same brief the job kept 5 of 5.

**An HTTP 200 with no answer in it** is a fault the pilot did not show. It came three times in this run: to the plain script's one request, and to the job's first two tries of section 3 (HTTP 200 after 69.6 and 68.2 seconds, replies of 285 and 286 bytes). The job waited and tried again; the script had ended ([empty_replies.json](live-portal/briefs-oss-20b/empty_replies.json)). The relay keeps sizes and times, not the reply's text, so what those replies held is not known.

**The follow-up request failed every time again.** Six were sent, one after each answer the Portal gave. Five were refused with HTTP 502 and the 203-byte reply, after 197.4, 86.5, 66.0, 297.8 and 78.8 seconds. The sixth timed out (HTTP 504 after 437.5 seconds).

### The brief on `gemma4`

The plain script's one request timed out after 438.6 seconds (HTTP 504), and the script ended with 0 turns kept. The job was accepted at 01:18:25 UTC. At 06:16 UTC it did not have its plan and was on try 14. Of the 12 requests the relay recorded for it, eight timed out (HTTP 504 after 437.5 to 444.7 seconds, the last one sent at 06:08:18 UTC, after the wake), one was refused after 88.5 seconds with HTTP 502, "Model returned a function that was not advertised in this request." ([provider_errors.json](live-portal/brief-gemma4-2/provider_errors.json)), and three could not connect before our machine slept. No run of ours has kept a reply from `gemma4`.

### The 30 farm messages

Each message is read once and the reading is compared with the answer written down for it beforehand.

**Second run, stopped** (commit `97959fe`, from 02:03 UTC). The first message was answered on the second try, in 167.5 seconds; the first try had timed out after 438.8 seconds. The reading differed from the expected one in one field: it put pen 3 on the feed, and the report names pen 3 for the dead birds only (the row's words: "feed pen: first reading 3, second reading None"). Code alone would not have stopped it (`stopped_by_code` is false): 3 is a number in the message. The fault was ours. The list of fields we had added to the message in `97959fe` had lost the words that a pen is given only if the report says which. They were put back in commit `a23bfc2`. The next eight messages are in the record as `no_answer`. Every request for them failed in the minutes before our machine slept (one got no reply, the rest could not connect), so they say nothing about the reader or the Portal. The run was stopped ([rows.jsonl](live-portal/accuracy-second-stopped/rows.jsonl)).

**Third run, not finished** (commit `a23bfc2`, from 06:09 UTC). The same first message was read exactly, on the first try: the answer came in 83.8 seconds, the follow-up request was refused after 55.6 seconds, and the row took 140.6 seconds. At 06:16 UTC the record had that one row: 1 exact, 0 different, 0 without an answer, 29 messages not yet read ([rows.jsonl](live-portal/accuracy-third/rows.jsonl)).

### The schema question, sent again

Two of the three schema variants were sent again, at 02:04 and 02:12 UTC ([schema-variants-2](live-portal/probe/schema-variants-2/)). Both timed out, after 448.1 and 437.8 seconds. That makes five requests in all, and every one timed out. Which part of the schema the model gets wrong is still open.

## What this does and does not show

- One brief does not measure how often either way finishes. It showed what the replies look like, and that was enough to find five things: OpenMinion hands an answer back inside its own envelope, its follow-up request fails every time on this model and network, the Portal's public failure share counted only those follow-up requests while we watched, and two faults of ours in how a reply is read.
- A made-up key, sent once to each provider, was refused with HTTP 401 by both, and neither repeated the key in its reply ([wrong-key.json](live-portal/probe/wrong-key.json)).
- There is no second provider to compare with. Groq's free plan refused every request ([live-groq.md](live-groq.md)), so what the Portal runs show is not split into the network's part and the model's part.
- The records: the pilot's [run.json](live-portal/pilot/run.json), [results.jsonl](live-portal/pilot/results.jsonl), [report.md](live-portal/pilot/report.md) and [report.json](live-portal/pilot/report.json), and the files linked above.
