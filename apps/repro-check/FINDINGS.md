# Raw findings log (OpenMinion 0.1.25, Windows 11, Python 3.14.3)

Each entry: what I ran, what I saw, what I have not checked yet. Nothing here is a confirmed bug until it has a minimal repro.

## 2026-12-03 18:16 JST: `doctor --check-turn` sent 9 provider requests in 30 seconds when the provider answered 503

- Ran: `openminion setup --provider gemini --model gemini-3.6-flash --no-chat`, then `openminion doctor --check-turn`.
- Saw: 9 lines `POST .../v1beta/openai/chat/completions` between 18:16:48 and 18:17:13 (eight `503 Service Unavailable`, one `429 Too Many Requests`), then `doctor.normalization.summary status=fail ok=False fail=1 warn=3 checks=27`, failed finding `agent.turn_smoke`.
- Not checked: what the docs promise for `--check-turn` (the provider README says `--check-provider` is "one bounded, potentially billable validation request"); whether the retries come from the provider adapter or from the turn loop; whether a retry limit is configurable.

## 2026-12-03 18:16 JST: `setup --no-chat` wrote the config under the current directory

- Ran the setup command above from the project directory (not a git repository at that time), no `--config`, no `OPENMINION_HOME`.
- Saw: `Configuration saved at <project>\.openminion\agents.json`.
- docs/getting-started.md (last updated 2026-11-21) says: "On the default root it writes `~/.openminion/agents.json`".
- Not checked: whether this is the documented project-scoped default for non-interactive setup; whether `~/.openminion` exists on this machine.

## 2026-12-03 18:17 JST: a working real-model turn

- `gemini-3.5-flash-lite` through the `gemini` preset: `doctor --check-turn` made one request (`200 OK`) and ended `status=ok ok=True fail=0 warn=3 checks=27`.
- `gemini-3.5-flash` returned 429 (free-tier quota) on a direct one-request probe; `gemini-3.6-flash` (the preset's recommended model) returned 503 at the time.
- Not checked: what the 3 warnings are.

## 2026-12-03 18:33 JST: plain and `output_type` first turns end with the canned clarify message (known: #719)

- Ran: `repro/second_turn.py` (four scenarios) on `gemini-3.5-flash-lite`; scenarios A and B again on `gemini-2.5-flash`.
- Saw on flash-lite: A (structured, fresh session) canned; B (two plain turns) canned twice; C plain 1 canned; D forced-tool turn 1 answered. On 2.5-flash: B canned twice.
- Reason, printed by `repro/why_rejected.py`: `A new task requires an objective`. The model sent `task_update` with `operation: "start"`, a verbatim `user_quote`, and no `objective`. `TaskContextUpdate.objective` defaults to `None` in the schema; `updated_task_context` raises for `start`/`replace` without it. The log event says only `invalid_or_missing_update`.
- Already reported upstream as #719 (2026-11-10, on 0.1.19 with Groq models), open, same proposed fix (fall back to the verbatim objective). What this adds: it still reproduces on 0.1.25, and on the `gemini` preset.
- Workaround used in `repro_check.py`: one sentence in the instructions telling the model to include `objective`, plus a bounded retry (3 attempts, fresh session each) when the canned text comes back and the tool did not run. Run 18:42: search turn 1 attempt, verdict turn 2 attempts.

## 2026-12-03 18:33 JST: other things seen in the same runs, not investigated

- `result.text` starts with `openminion: ` in every run.
- Scenario C, structured second turn: `AgentOutputValidationError`, raw text `openminion: {\n  \"color\": \"blue\"\n}` (quotes arrive backslash-escaped, and the prefix is in front of the JSON).
- Scenario D: a second `Agent` built with the same `session_id` answered "You haven't asked about any order yet". Not checked whether history is per Agent instance or whether the model ignored it.
- Free-tier Gemini: `gemini-3.6-flash` and `gemini-3.8-flash` returned `RATE_LIMITED` / HTTP 503 at 18:36; only `gemini-3.5-flash-lite` and `gemini-2.5-flash` answered.

## 2026-12-03 about 18:50 JST: `doctor --check-turn` on 503, reproduced without a real provider

- Ran: `repro/provider_503.py 503` and `repro/provider_503.py 429 20` (local stub, temporary config directory, no key).
- Saw with 503: 9 requests at 0.0, 0.3, 0.9, 1.3, 1.6, 2.2, 2.7, 3.0, 3.6 seconds; doctor ran 12.7 s, exit code 1. With 429 and `Retry-After: 20`: 1 request; doctor ran 10.0 s.
- Searched upstream issues for `doctor check-turn` and `retry 503`: no report of this. Draft: `samples/report3.md`.
- Not checked: which retry layers produce nine; whether the count is documented anywhere.

## 2026-12-03 18:52 to 18:58 JST: two more ways the same canned reply appears

- `user_quote` over 2048 characters. With a 2,300-character user message the model copied the whole message into `task_update.user_quote`; `TaskContextUpdate` limits it to 2048, the turn was rejected three times in a row (`1 validation error for TaskContextUpdate ... string_too_long`). Related upstream: #804 (messages over 12,000 characters).
- `user_quote` not an exact substring: `Task update must quote the latest user input`, seen twice in one search turn.
- Moving the draft into `instructions` and keeping the user message to one line removed the rejections but the verdicts became wrong on all three samples (every check "NO", or "ready" for a draft with no Expected section). Not checked whether instructions are truncated or placed where the model weighs them less. Reverted. The three wrong outputs are kept in `runs/reverted_design/`.
- Current design: the user message starts with one fixed short line and the instructions tell the model to quote exactly that line. Runs at 18:56 and 18:57 (`runs/boolean_design/20261203-185656-report3.json`, `runs/boolean_design/20261203-185753-report2.json`): `report3` ready, 1 attempt per turn; `report2` likely_duplicate #719, 1 attempt per turn; `report1` stopped by the provider's free-tier rate limit (HTTP 429) before a verdict.

## 2026-12-03 18:41 and 18:42 JST: `repro_check.py` end to end

- `samples/report1.md` (the doctor retry draft, no Expected section): verdict `needs_work`, `expected NO`, 3 searches, no duplicates. Output: `runs/boolean_design/20261203-184141-report1.json`.
- `samples/report2.md` (the finding above, written as a new report): verdict `likely_duplicate`, #719 found with 1 search. Output: `runs/boolean_design/20261203-184255-report2.json`.

## Notes

- `pip install openminion` on Python 3.14.3 worked (the package classifiers list 3.11 only). The venv is 187 MB.
- `doctor` prints several hundred INFO log lines by default.

## 2026-12-03 19:13–19:27 JST: the boolean checklist was wrong once, replaced by passages

Times are from the names of the files in `runs/`. All output from before 19:20 is now in `runs/boolean_design/`, except the three runs of 18:54–18:55, which are in `runs/reverted_design/`.

- 19:18. Recording the demo transcript, `samples/report1.md` (no Expected section) came back `ready` with `expected yes`. The same draft was `needs_work` at 18:41 and 18:59. The design at that time asked the model for five booleans, and the application trusted them. Output kept in `runs/boolean_design/`.
- Change: `submit_verdict` now takes one passage per checklist item, copied from the draft, or an empty string. `verify_quotes` marks an item "yes" only if the passage is in the draft. 5 new tests, 19 in total.
- 19:22. First run of the new design: the verdict turn got the canned clarify reply 3 times and the run exited with code 4. `repro/why_rejected.py` showed `Task update must quote the latest user input`: the model had copied the whole draft into `task_update.user_quote`, not exactly. My new instruction said "quote ... word for word from the draft", and my tool arguments were named `*_quote`, next to the runtime's `user_quote`.
- Change: arguments renamed to `*_passage`; the hint now says `user_quote` is exactly the first line and never any part of the draft.
- 19:26. `samples/report1.md` → `needs_work`, `expected NO`, verdict turn 2 attempts (the first was rejected with `A new task requires an objective`, the cause in upstream #719).

What this shows about the building block: the names and the wording of an application's own tool arguments change how the model fills the runtime's `task_update` argument, because both are in the same tool call.

## 2026-12-03 19:28–19:52 JST: four designs measured against the `task_update` rejection

Model `gemini-3.5-flash-lite`, three sample drafts. "Rejected" means `resolve_entry_task_update` raised and the runtime replaced the turn with its canned clarify reply; the exception text comes from a wrapper like `repro/why_rejected.py`. Output of the runs that finished is in `runs/experiments/`.

| Time | Design | Result |
|---|---|---|
| 19:26–19:33 | Two turns (search, then verdict), draft in the user message with a fixed first line, hint "user_quote is exactly the first line, never the draft; always include objective" | 4 runs. Search turn: accepted first time in 4 of 4. Verdict turn: attempts 2, 3, 1, and one run that failed after 3 rejections (exit code 4). |
| 19:36–19:41 | Same, hint changed to "Leave the optional task_update argument out of your tool call. If you include it anyway: ..." | 4 runs. Search turn: accepted first time in 4 of 4, and the model sent no `task_update`. Verdict turn: rejected 3 of 3 attempts in 4 of 4 runs (9 times `A new task requires an objective`, 3 times `Task update must quote the latest user input`). |
| 19:44–19:47 | One turn with both tools, first call forced to `search_issues`, same hint | 3 runs, all produced a verdict inside the main turn. Attempts 1, 1, 3. One wrong verdict: the model searched once with five keywords, got 0 hits, and judged the #719 draft `ready`. |
| 19:50–19:52 | One turn, user message reduced to one line, draft returned by a forced zero-argument tool `read_draft` | 3 runs. The model sent `task_update` without `objective` on almost every attempt: 3 attempts, 6 rejections and exit code 4, then 2 rejections and an HTTP 429 from the free tier. |

What I take from it:

- The runtime adds `task_update` only to the first tool call of a turn. A later call in the same turn (`submit_verdict` after `search_issues`) cannot be rejected for it. Putting both tools in one turn removes the verdict turn's rejections.
- Whether the model fills `task_update` correctly depends on which tool the first call is and on the wording around it. With the same model: with the draft in the user message behind a fixed first line, a first call to the one-argument search tool was accepted first time in 17 of 17 two-turn runs today (8 before 19:20, 9 after); a first call to the ten-argument tool or to a zero-argument tool was rejected most of the time.
- "Leave it out" worked for the one-argument tool and made the ten-argument tool worse.
- A five-keyword GitHub search returns nothing because every keyword must match. The search tool now retries once with "any keyword" and labels the result, and `submit_verdict` is refused until a second search when nothing has been found.

The design in the repository after 19:55: one turn, `search_issues` forced first, the 18:56 hint wording, passages checked by the application, the two-turn verdict as a fallback only.

## 2026-12-03 19:57–20:30 JST: the tool flagged my own 503 draft as a duplicate, and it was right

**Free-tier quota.** At 19:57 `gemini-3.5-flash-lite` and `gemini-2.5-flash` started answering HTTP 429 with quota id `GenerateRequestsPerDayPerProjectPerModel-FreeTier`: the daily request quota was used up by the experiments above. The runs below use `gemini-3.1-flash-lite` and `gemini-3-flash-preview`, which have their own quota.

**20:07–20:11, `gemini-3.1-flash-lite`, the 19:55 design.** Three runs, each finished in the main turn at the first attempt; the model sent no `task_update`.

- `samples/report2.md` → `likely_duplicate`, #719. One search, 4 hits.
- `samples/report1.md` and `samples/report3.md` (both about `doctor --check-turn` on 503) → `likely_duplicate`, #717 and #759. The model's five-keyword search matched nothing; the tool's "any keyword" retry returned them.

I read #717 and #759 (GitHub API, 20:13):

- #717's own reproduction output shows the same pattern I reported: nine requests in 3.9 seconds, 0.3 and 0.6 seconds apart, because `max_retries=2` and `backoff_ms=300` are fixed. Its fix (#795, released in 0.1.24) makes the retry wait for a `Retry-After` hint; "with a missing or malformed hint, behaviour is the same as today".
- #759 (open) is the request to replace the constant backoff, and names `PROVIDER_ERROR` next to `RATE_LIMITED` as retried on that schedule.

So the 503 burst is the known constant backoff, and my draft is a duplicate. I did not file it. What I can add to #759 as data from 0.1.25: `repro/provider_503.py 503` → 9 requests in 3.6 s; `429` with `Retry-After: 3` or `20` → 1 request (20:15).

**My mistake.** At 18:50 I searched twice with queries where every keyword had to match (`doctor check-turn`, `retry 503`), found nothing, and wrote "no report of this" above. I had seen #717's title and wrote "related but different" in the draft without reading #759. The entry at 18:50 is left as written; this entry corrects it.

**Two rules added to the application** (26 tests):

- A line break that arrives as the two characters backslash-n counts as whitespace. In the 20:09 run the model sent a two-line passage that way and the passage check failed for a passage that was in the draft.
- One passage proves one item. In the same run the model gave the same passage for `steps` and `expected`.

**A third observation, checked this time: where `setup --no-chat` writes the config.** `repro/setup_config_path.py`: in an empty directory, with no `OPENMINION_HOME`, `--config` or `--home-root`, `openminion setup --provider gemini --model stub-model --no-chat` writes `<cwd>/.openminion/agents.json` and nothing under the home directory. docs/getting-started.md (last updated 2026-11-21) says "On the default root it writes `~/.openminion/agents.json`". Six manual searches at 20:30 found no report of it; the closest is #591 (closed), about `status` and `service` reading the home config while `run` and `doctor` read the one in the current directory. Drafts: `samples/report4.md` (complete) and `samples/report5.md` (four sentences, no version, no expected path).

**20:19–20:28, the two new drafts.**

| Time | Model | Draft | Result |
|---|---|---|---|
| 20:19 | `gemini-3.1-flash-lite` | report4 | Turn timeout after 180 s, exit code 3. Not investigated. |
| 20:21 | `gemini-3.1-flash-lite` | report5 | `ready`. Wrong: the model gave "There is nothing in my home folder." as the expected behaviour. The passage is in the draft, so the application accepted it. |
| 20:23 | `gemini-3.1-flash-lite` | report1 | `needs_work`, `expected NO`, #717 and #759 listed as possible duplicates. |
| 20:26 | `gemini-3-flash-preview` | report5 | `needs_work`: "version and platform", "an explicit statement of the expected file path". Three searches. Main turn, first attempt, `task_update` sent and accepted. |
| 20:28 | `gemini-3-flash-preview` | report4 | `ready`, four searches, no duplicate. Main turn, first attempt. |

What the 20:21 run shows: checking that a passage is in the draft stops the model from claiming something the draft does not contain. It does not stop the model from pointing at the wrong sentence. The output prints the passage, so a reader can see it.

## 2026-12-03 20:31–21:15 JST: four recordings of the demo, three more application rules

All model runs below use the one-turn design. Output files are in `runs/` (last recording) and `runs/experiments/`.

**20:31–20:37, `gemini-3-flash-preview`.** All four model runs ended with `RATE_LIMITED`. The free tier's per-day quota for this model was used up after the 20:26 and 20:28 runs; at 20:38 the 429 body gave a retry delay of 73,354 seconds. I switched back to `gemini-3.1-flash-lite`.

**20:38–20:49, `gemini-3.1-flash-lite`.** At this time the tool added any-keyword matches only when a search returned nothing.

| Time | Draft | Result |
|---|---|---|
| 20:40 | report2 | `likely_duplicate`, #719. |
| 20:41 | report3 | `ready`. Wrong. The search `doctor check-turn retry` matched two issues with all keywords (#834, #488), so no any-keyword search ran and the model never saw #717 or #759. |
| 20:44 | report4 | `ready`. |
| 20:49 | report5 | `needs_work`: version missing. "There is nothing in my home folder." was again accepted as the expected behaviour. |

At 20:50 I ran the same keywords by hand. All keywords: #834, #488. Any keyword: #834, #882, #759, #717, #888 first.

**Rule changed (28 tests):** when fewer than five issues match all the keywords, the tool adds issues that match any of them, up to eight lines, under a separate heading. One search is now at most two GitHub requests.

**20:52–21:00, `gemini-3.1-flash-lite`.**

| Time | Draft | Result |
|---|---|---|
| 20:54 | report2 | `likely_duplicate`, #719 (5 issues returned, 1 with all keywords). |
| 20:56 | report3 | `needs_work`, with #717 and #759 listed. The model's verdict was `ready` although it listed both issues. It gave the same passage for "actual" and "evidence", so "evidence" was counted as "NO". |
| 20:58 | report4 | `ready`. |
| 21:00 | report5 | `ready`. Wrong, for the same reason as at 20:21. |

**Rule added (30 tests):** `ready` with a confirmed duplicate becomes `likely_duplicate`. If the model lists an issue the search returned as possibly the same, a person should read it before filing.

**21:02–21:14, `gemini-3.1-flash-lite`.** This is the recording in `demo/transcript.txt`.

| Time | Draft | Result |
|---|---|---|
| 21:06 | report2 | `likely_duplicate`, #719. |
| 21:08 | report3 | `likely_duplicate`, #717 and #759. Model's verdict `ready`, changed by the new rule. The model wrote "None" as an item of `missing`. |
| 21:10 | report4 | `ready`. |
| 21:14 | report5 | `needs_work`. For "expected" the model gave "The configuration file should be saved in the user's home folder.", which is not in the draft, so the item was "NO". |

**Rule added after the recording (31 tests):** a `missing` item that only says "None", "n/a" or "nothing" is dropped. The transcript therefore shows `30 passed` and a `- None` line.

**Counts.** 19 saved runs of the one-turn design since 20:07 (17 on `gemini-3.1-flash-lite`, 2 on `gemini-3-flash-preview`): every one finished in the first attempt of the main turn, with no fallback turn. Not saved: one turn timeout (20:19) and the four rate-limited runs (20:31–20:37). `samples/report5.md` on `gemini-3.1-flash-lite`: `ready` at 20:21 and 21:00 (wrong), `needs_work` at 20:49 and 21:14.

## 2026-12-03 22:47 JST: corrections after a review of the submission

I submitted without a review. Three reviewers then read the repository (two Claude agents, one GPT model through the Codex CLI); they changed nothing. I checked each finding myself. What was wrong, and what I changed:

**In the rules (45 tests; they were 31).**

- A failed search request counted as a search, so after two HTTP 403 answers the model could submit `ready` with no search done. Now only a search that GitHub answered counts; if none did, the tool prints no verdict and exits with code 6. If the any-keyword request fails, the all-keyword results are kept (they were thrown away).
- A passage that was only a section heading (`## Expected` over an empty section) was accepted. Heading lines no longer count as body text.
- The parts of a passage shortened with "..." could be in any order, and the same sentence cut two ways proved two items. Parts must now be in the draft's order, and two passages are different only if one has at least 8 characters the other does not cover. I replayed the 26 saved runs that recorded their passages against the new rule: 25 give the same checklist; the 20:09 run differs because it was made before the backslash-n rule existed.
- When the application changed the verdict it still printed the model's "next step", written for the other verdict. The saved 21:08 run says `likely_duplicate` and "File the report noting that it complements #717 and #759". The application now writes that line itself and prints the model's sentence below it. The transcript and the video show the old output.
- `ready` survived when the model itself listed something as missing. It is now `needs_work`, unless the only thing listed is the version or platform.
- Only one of the four core checks had a test for "a failed core check blocks ready". All four have one now.
- With no configuration the tool printed a Python traceback. It now prints two lines and exits with code 5.

**In what I wrote.**

- Heading of the first entry: the nine requests against the real provider took 25 seconds (18:16:48 to 18:17:13), not 30.
- The entry of 18:33 says #719 was "already reported". I learned that at 18:42, from this tool's run on my draft (`runs/boolean_design/20261203-184255-report2.json`), and then read the issue; the line was added to that entry afterwards.
- Row 19:44–19:47 of the table says "one wrong verdict". Two of the three were wrong: `report2` and `report3` both came out `ready` (`runs/experiments/20261203-194544-report2.json`, `...-194750-report3.json`). The row of 19:50–19:52 leaves out a run that did finish, `...-195028-report2.json`: `ready`, also wrong.
- "The runtime adds `task_update` only to the first tool call of a turn" is not what the installed source says. `modules/brain/loop/context/task_entry.py` adds the argument to every tool of the model's first response to a new user input, and `task_context.py` accepts exactly one update from that response. What I observed stands: `submit_verdict`, called in a later response after the search result, was not rejected for it.
- "Constant backoff" is the wording of #759's title. In `modules/llm/runtime/flow.py` the wait doubles inside one retry loop; my nine requests show 0.3 s and 0.6 s three times over, so the loop is repeated.
- "17 of 17" first search calls accepted: 15 with the fixed first line and 2 before that design. Not every one of those runs saved a per-call log, so part of this count rests on my notes at the time.
- The README said the repository had 215 open issues. I cannot reproduce that number. The search API gave 165 open issues at 22:45; `open_issues_count` was 219 then, and it includes pull requests.
- The README said `examples/sdk/sessions.py` and `structured_output.py` failed. I ran `repro/second_turn.py`, which repeats their shape, not the example files.
- "Six manual searches at 20:30 found no report" of the config path means: none of the searches I made found one.

## 2026-12-04 18:26-18:43 JST: no verdict on `gemini-3-flash-preview`, then a second recording on `gemini-3.1-flash-lite`

**18:26-18:36, `gemini-3-flash-preview`.** Two runs, no verdict.

| Started | Draft | Result |
|---|---|---|
| 18:26 | report2 | Exit code 3 after 197 s: "turn timed out: Turn execution timed out after 180.00 seconds." |
| 18:30 | report3 | Exit code 1 after 345 s: "PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed with HTTP 503: HTTP 503)." |

I stopped the script after the second run. At 18:36 one direct request to the same model returned HTTP 429 with quota id `GenerateRequestsPerDayPerProjectPerModel-FreeTier` and a retry delay of 80594 s. I did not log how many provider requests the two runs made, so I cannot say how the day's quota was used.

**18:37-18:42, `gemini-3.1-flash-lite`, commit `29c06fe`.** This is the recording in `demo/transcript_2.txt`: one run per draft, no trial runs before it.

| Saved | Draft | Result |
|---|---|---|
| 18:38 | report2 | `likely_duplicate`, #719. |
| 18:39 | report3 | Model: `ready`, with #717 listed. Application: `likely_duplicate`, and the "next step" line is the application's. #759 was not listed in this run. |
| 18:41 | report4 | `likely_duplicate`, #976. I filed #976 from this draft on 2026-12-03, after the first recording. |
| 18:42 | report5 | `likely_duplicate`, #976. "version" is NO. For "expected" the model quoted "There is nothing in my home folder." The sentence is in the draft and was accepted; it states what happened, and the draft has no expected result. |

## 2026-12-08 20:24-20:29 JST: two verdicts on `gemini-3-flash-preview`, then HTTP 429

Commit `8c807c0`. At 20:24 one direct request to the model was made; its output was not saved. Then one run per draft, recorded in `demo/transcript_gemini3_partial.txt`.

| Saved | Draft | Result |
|---|---|---|
| 20:25 | report2 | `likely_duplicate`, #719. Two searches. Main turn, first attempt. |
| 20:27 | report3 | `ready`, no duplicate listed. Three searches. In its text the model names #717 and #759 and says neither covers the nine requests of `doctor --check-turn`. The application changed nothing: it acts on listed duplicates, and none was listed. |
| (none) | report4 | Exit code 1 after 60 s: "RATE_LIMITED ... (openai rate limited: HTTP 429)". The script stopped; report5 was not run. |

The same draft, report3, was recorded on `gemini-3.1-flash-lite` on 2026-12-04 as model `ready` with #717 listed, which the application turned into `likely_duplicate`. The two models read the relation between the draft and #717 differently. I have one run of each, so I cannot say which reading is the stable one. I did not read the 429 body, so I do not know whether it was the per-minute or the per-day limit.
