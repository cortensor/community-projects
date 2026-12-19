# Test results

Measured numbers only. Failures are reported as they happened.

## Upstream activity

Read-only GitHub searches on `openminion/openminion`, 2026-11-18 10:01 UTC (`gh api search/issues`, `total_count`
only; no thread text kept). These are the counts quoted in the README.

| Query | Count |
|---|---:|
| issues created 2026-10-18 to 2026-11-17 (31 days) | 188 |
| pull requests created 2026-10-18 to 2026-11-17 | 318 |
| open issues and pull requests | 107 |
| open issues labelled `status:awaiting-release` | 18 |

GitHub search counts move as items are deleted or transferred; a nearby window (2026-10-16 to 2026-11-16) gave 186
issues and 322 pull requests.

## Fixture run (real model)

Synthetic fixture `fixtures/sandbox-repo.json` (6 invented threads, one per follow-up action, plus a
planted fake quote used only in offline tests), compared with the hand-written readings in
`fixtures/sandbox-states.json`. Script: `scripts/reader_run.py`. Provider `anthropic` (built-in
OpenMinion 0.1.23 adapter), model `claude-haiku-5-5`, 2026-11-17. USD from `config/prices.toml`
and the token counts OpenMinion reports.

| Run | Change before the run | Concurrency | Readings that validated | Rejected by quote guard | Failed (no valid reading) | Model calls | Tokens in / out | USD | Seconds |
|---|---|---|---|---|---|---|---|---|---|
| 1 | first version | 4 | 0 | 0 | 6 | not reported (all raised) | not reported | 0.120000 (booked at reserve) | not recorded |
| 2 | full JSON template in the message; one session per thread | 4 | 2 | 1 | 4 | 14 (2 turns) | 58,525 / 5,956 (2 turns) | 0.088831 | 118.8 |
| 3 | same, run one at a time | 1 | 4 | 2 | 2 | 28 (4 turns) | 113,659 / 10,599 (4 turns) | 0.056665 | 151.5 |
| 4 | typed `submit_reading` tool added | 4 | 6 | 3 | 0 | 50 | 257,758 / 20,128 | 0.035840 | 187.7 |
| 5 | prompt: ETA needs its quote; follow-up must be a maintainer post | 4 | 5 | 2 | 1 | 42 (5 turns) | 216,747 / 16,267 | 0.049808 | 160.7 |

- Failed turns raise inside OpenMinion, so their token counts are lost; each is booked at the
  per-turn reserve (USD 0.02), which overstates their cost.
- In run 4, all 6 readings came from the validated final reply (`output_type`); 0 needed the
  `submit_reading` arguments. In runs 1 to 3, failures were replies with missing keys, invented
  keys (`eta`, `follow_ups`) or a `reader:` prefix around a partial object. In run 5 the one failure
  gave `agreed_eta` as text ("next release") instead of a date.
- Guard rejections in runs 4 and 5: `last_follow_up_at` pointing at a post that is not a maintainer
  post (threads 104 and 106), and an ETA without its quote (thread 105, run 4). Rejected readings
  become `waiting_on: unclear` and are counted, as designed (ADR 0003).
- Accepted readings matched the hand-written `waiting_on` in every case (3 of 3 in both runs 4 and 5).
- One turn makes 5 to 10 model calls (purposes reported by OpenMinion: entry, freshness check,
  act ×2, judge, reflect); in run 5 a thread used 33,345 to 55,252 input tokens.
- Spend ledger after the five runs: USD 0.351144 of the USD 20.00 limit; every run stayed under
  the USD 1.00 per-sweep limit. Five single-thread debugging turns ran outside the ledger while the
  output problems were investigated: four reported 104,128 input and 10,278 output tokens
  (USD 0.015552); the fifth raised before reporting.

## Offline tests

Latest: Depot CI on 19 December 2026 UTC (`.depot/workflows/gerbang.yml`, openminion 0.1.27): `uv run --frozen pytest -q`
reported **645 passed** in 53.47 s on the content of the v1.2.0 tag, with no key and no network. Before it: **595 passed** in
47.89 s (commit 798c236, 18 December 2026 UTC). The public workflow also runs `scripts/check_demo_shell.sh`
under bash 3.2, which runs `demo/run.sh` against a stand-in `docker` and checks the calls it makes. Since fa4f477 both
the Depot gate and the public workflow also build the wheel and sweep the sample with it from an empty folder (ADR 0028).

First public run: GitHub Actions run 44279632622 (2026-11-18, commit 564e987, openminion 0.1.23) reported
**282 passed** in 46.9 s, with no key and no network.

`tests/test_agents.py` runs the same code against a local fake of the Anthropic Messages API
(127.0.0.1, no key): every fixture thread read by its own subagent with one `get_thread` call each,
the planted fake quote rejected, a prose reply counted as failed, a reading recovered from
`submit_reading`, zero-token telemetry estimated, a provider error counted, and a budget stop with
no request sent. `tests/test_spend.py` covers holds, limits across sweeps, estimates and the ledger.

## Fixture sweep (offline)

`followthrough sweep --fixture` on 2026-11-17 (saved readings, clock 2026-11-20T09:00:00Z, no key,
no network), same digest counts in `--lang en` and `--lang ms`:

| Action | Threads |
|---|---:|
| Follow-up due | 2 |
| Take-over allowed | 1 |
| Maintainer reply pending | 1 |
| Ready to verify | 1 |
| No action | 1 |

6 threads read, 0 readings rejected by the quote check, 0 threads unread; every thread got the
action the fixture expects. With the planted fake quote swapped into thread 101's reading, the
guard rejects it and the digest counts 1 rejection (thread 101 becomes "No action", reason
"unclear"). `tests/test_digest.py` (19 cases) covers these, the Malay output, the absence of any
thread text in the digest, the partial digest, and live-mode usage errors stopping before any
network request.

## Drafts (real model)

`scripts/draft_run.py` on 2026-11-17 over the synthetic fixture (saved readings, clock
2026-11-20T09:00:00Z), drafter `claude-sonnet-5-5` through the OpenMinion `anthropic` provider.
The fixture has 4 threads whose action needs a draft (2 × FOLLOW_UP_DUE, 1 × TAKEOVER_ALLOWED,
1 × READY_TO_VERIFY). A draft counts as saved only if it passes the checks (≤ 120 words, every
computed date verbatim, release tag present, no @mentions).

| Run | Drafter set-up | Saved / drafts | Failures | Words (saved) | USD |
|---|---|---:|---|---|---:|
| 1 | reply JSON only (`output_type`) | 1 / 4 | 3 × reply did not validate | 82 | 0.0719 |
| 2 | same, raw reply kept | 3 / 4 | 1 × runtime blocked the reply as an "unexecutable tool envelope" | 82, 93, 71 | 0.0617 |
| 3 | + typed `submit_draft` tool | 3 / 4 | 1 × runtime replied "could not safely update the task conditions" (no tool call) | 80, 85, 76 | 0.1116 |
| 4 | same as run 3 | 4 / 4 | none | 79, 74, 94, 69 | 0.1176 |

All saved drafts passed every check; no draft failed the checks themselves, only the reply step.
Adding the typed tool raised input tokens from about 3,300 to about 10,000 per draft (tool schemas
in every request). Total spend for the four runs: USD 0.36; budget ledger total after them: USD 0.71.
Both failure messages come from the OpenMinion runtime, not from the model's draft; they are
counted, never saved, and the thread stays in the digest.

### Drafts for the frozen result (ADR 0035, 2026-12-18 UTC)

`scripts/results_drafts.py`, started 2026-12-18T21:05:46Z, drafter `claude-sonnet-5-5`, over the 20 rows of
`docs/results/openminion-2026-12-17.json` whose action needs a draft (19 × FOLLOW_UP_DUE, 1 × TAKEOVER_ALLOWED).
The drafter saw each row's action, reason, dates and CONTRIBUTING step only; no thread text, no GitHub request.

| Rows | Saved on attempt 1 | Retries | Words (saved) | USD booked (ledger) | Estimated turns | Seconds |
|---:|---:|---:|---|---:|---:|---:|
| 20 | 20 | 0 | 70 to 89 | 0.40 | 20 of 20 | 928.7 |

All 20 turns ended with an output-validation error on the final reply; each draft was taken from the arguments of
the typed `submit_draft` tool call, then checked. Each of those turns was booked at the 0.02 per-turn reserve
(budget ledger entry `results-drafts:20261218T210546Z`: 20 turns, 20 estimated), so USD 0.40 is the booked amount,
not a cost priced from tokens.

Every saved draft passed the drafter's checks (≤ 120 words, every computed date verbatim, no @mentions). The drafts
are in `docs/results/openminion-2026-12-17.drafts.json` and fold under their rows on the result page; none is posted.

## Approval gate (H4, offline)

`tests/test_post.py` runs the publisher on the real OpenMinion runtime against a local fake model
that calls `post_comment`, with GitHub replaced by a fake `urlopen` that records every request:

| Case | Expected | Result |
|---|---|---|
| no approver | paused, 0 model requests, 0 HTTP | pass |
| approver says `deny` | approver sees the exact body; 0 HTTP | pass |
| approver says `allow_once` | exactly 1 POST to `/repos/<sandbox>/issues/7/comments` with the approved body | pass |
| repo not on the allow-list | refused before approver, model and HTTP | pass |
| empty allow-list | refused, 0 HTTP | pass |
| shipped config (allow-list = the sandbox only) on `openminion/openminion` | refused before approver, model and HTTP | pass |
| publisher message (config) parses as an explicit `post_comment` request | yes (regression for the live finding below) | pass |
| stop file via env or repo-local file | exit code 5 before anything | pass |
| stop file created while the approval prompt is open | exit code 5 from inside the tool, 0 HTTP | pass |
| model changes the body after approval | not posted, 0 HTTP | pass |

Sabotage check: removing the allow-list check, the approved-body check or the pause on a missing
approver turns 4 of these tests red.

## Reminder ledger (H3, offline)

`tests/test_ledger.py` runs the fixture sweep (saved readings, real rules) through `sweep.draft_new`
with a fake drafter and a real SQLite ledger in a temporary folder. The fixture has 4 threads that
need a draft.

| Case | Expected | Result |
|---|---|---|
| first sweep | 4 drafts, all `new` | pass |
| second sweep, nothing changed | 0 drafts, drafter not called, 4 `unchanged` | pass |
| one thread gets a label and a later `updated_at` | exactly 1 draft (that thread, `changed`) | pass |
| same changed snapshot again | 0 drafts | pass |
| a draft that failed its checks | not recorded; drafted again next sweep | pass |
| one second before / at `expiry_days` | `unchanged` / `expired` | pass |
| same state, different action | `action_changed` | pass |
| two repos, same issue number | independent | pass |
| `followthrough sweep --draft` twice (CLI, fake drafter) | saved 4, then saved 0 | pass |
| ledger file contents | no thread title or comment text | pass |

Sabotage check: making the ledger forget rows, recording failed drafts, ignoring expiry, or dropping
labels from the state hash each turns at least one of these tests red (6, 1, 1 and 12 tests).

OpenMinion memory, measured for ADR 0007 (`tests/test_memory_gap.py`, six tests, all passing on 0.1.23):
`list` returns records past `expires_at` (also with `valid_at` / `as_of`); `search` by a full key
also returns another key; a namespace with `/` is rejected; upsert by key keeps one live record.

## Scheduling

`followthrough schedule --daily 06:30 --repo openminion/openminion`, run on the build host on
2026-11-18 (openminion 0.1.23, `echo` provider in a throw-away home, no model key):

| Step | Result |
|---|---|
| `cron create --cron "30 6 * * *" --tz UTC` | ok, `next_due_at` 2026-11-18T06:30:00+00:00 |
| `daemon start` (own free port) | started; pid file in the throw-away home |
| `cron run` | queued, then `finished` (started 00:31:47.649, finished 00:31:48.762 UTC: 1.1 s) |
| run summary | the task instruction, echoed by the `echo` provider |
| delivery | `failed` / `cron_delivery_failed` (no delivery target; recorded, not a proof failure) |
| `cron pause` | `enabled: false`, `next_due_at: null` |
| `daemon stop` | rc 0; daemon process alive afterwards: no |
| throw-away home | deleted |
| proof passed | yes; whole command 80 s wall time |

Afterwards on the host: 0 OpenMinion daemons from Follow-Through homes, 0 leftover temporary homes,
0 crontab lines mentioning Follow-Through. The 0.1.23 CLI has no `cron list` or `cron delete`; the
task lived only in the deleted home. The printed system cron line:

```
30 6 * * * cd <repo folder> && uv run followthrough sweep --live --repo openminion/openminion --draft >> out/cron.log 2>&1
```

Two manual probes before this command existed: (1) without a daemon, `cron run` returned `ok` with
state `queued` and the run never executed (pausing the task cancelled it); (2) with the default port,
`daemon start` failed on this host because another OpenMinion daemon already listened on 18789
("endpoint identity does not match"). Hence the daemon for the proof and the per-home port.

Offline (`tests/test_schedule.py`, 19 tests, fake `openminion` runner): the command order create →
daemon start → run → show → pause → daemon stop; a failed create starts no daemon; a run that never
leaves `queued` fails the proof and still pauses and stops; a daemon process that survives `stop` is
killed (real child process); model and GitHub tokens are not in the child environment and a secret
printed by the child is redacted; the throw-away home uses its own port and the `echo` provider and is
gone afterwards. Sabotage check: removing the kill, the token stripping, the redaction or the per-home
port turns 1, 2, 1 and 1 tests red.

## Diagnostics and telemetry

`followthrough doctor` on the build host (model key loaded, 27 s, nothing spent):

| Check | Status | ok / warn / fail |
|---|---|---|
| `openminion doctor --json`, project config (`anthropic`) | ok | 23 / 3 / 0 |
| `openminion doctor --check-turn --json`, `echo` provider | ok | 23 / 3 / 0 |

The 3 warnings in both: no identity profile for the agent, the untrusted-content boundary posture,
and the security summary that counts it. The saved `doctor.json` does not contain the model key
(checked by searching the file for the key value). Without the key, the project-config check fails on
`provider.anthropic.key` and `runtime.bootstrap`, as expected.

`telemetry.json` from one fixture sweep with the model reader (`sweep --fixture --reader model`,
claude-haiku-5-5, 2026-11-18): 6 reader turns, 3 accepted readings, 224,017 input and 17,495 output
tokens, 1 turn with estimated tokens, USD 0.05115. A turn record carries the OpenMinion run stats, for
example `llm_calls` 7, `tool_calls` 2, `duration_ms` 11,933. Total model spend so far: USD 0.77 of 20.00.

Offline (`tests/test_telemetry.py`, 4 tests): totals per kind, tokens and USD; free-text problems are
replaced by `other`; no thread text or model reply appears in the file; saved readings are not turns;
a fixture sweep writes `telemetry.json` next to `digest.json`. Sabotage check: keeping free-text
problems turns 2 tests red.

## Sandbox approval demo

Live, 2026-11-18 (01:07 to 01:20 UTC), on the project's own private sandbox repository
`aimanmalib/followthrough-sandbox`, with `claude-haiku-5-5` and `config/safety.toml`
`allow_post_repos = ["aimanmalib/followthrough-sandbox"]`.

1. `scripts/seed_sandbox.py` wrote fixture thread #101 (invented text: a contributor's report and a
   maintainer's request for a reproduction script). The first version looked for an existing issue
   through GitHub search, which had not indexed the new issue 10 s later, so a second run created a
   duplicate: sandbox issues #1 and #2 are the same thread. Fixed (plain listing, regression test);
   a third run reused #2 and posted nothing. Both issues were then used: one approved, one denied.
2. `followthrough sweep --live --repo aimanmalib/followthrough-sandbox --now 2026-11-26T09:00:00Z --draft`.
   GitHub stamps seeded posts with the seeding time, so the rules' clock is moved 8 days forward.
   Result: 2 threads read by the model, 2 x `FOLLOW_UP_DUE` ("maintainer request unanswered since
   2026-11-18"), 0 quote-guard rejections, 4 HTTP requests, 0 non-GET; 2 drafts saved
   (91 and 79 words, dates 2026-11-26 and take-over from 2026-11-29, no mentions). Reading cost
   USD 0.013 (18 model calls).
3. `followthrough post` on each draft:

| Step | Exit code | Comments on the issue (before -> after) | Write requests |
|---|---:|---|---:|
| stop file present (`PERANAN_HENTI`), answer `allow_once` | 5 | #1: 1 -> 1 | 0 |
| answer `deny` on #2 | 0 | #2: 1 -> 1 | 0 |
| answer `allow_once` on #1 | 0 | #1: 1 -> 2 | 1 |

The posted comment (`https://github.com/aimanmalib/followthrough-sandbox/issues/1#issuecomment-6966060777`)
is byte-identical to the saved draft (`diff` empty, trailing whitespace ignored).

Failure found on the way: the first `deny` and `allow_once` runs both ended `not_posted` with 0 tool
calls. The approver was never asked, so that first `deny` proved nothing and is not counted above.
OpenMinion's freshness classifier read the dated comment as a question about current facts, and the
runtime answered it itself ("Missing exact-date evidence for an exact-date freshness answer").
OpenMinion skips that classifier for explicit tool requests, so the publisher message now starts with
"Call post_comment" (config, ADR 0009). After the change the approver received the exact draft body.

Known limits of this demo: every seeded post comes from one account (the sandbox owner), so the
author roles are carried in the text and the reader still classified both threads correctly; the
clock is moved with `--now` rather than waiting 8 days. Total project spend after the demo: USD 0.85
of 20.00.


## Live sweep (read-only)

`openminion/openminion`, 2026-11-18 (01:34 to 03:03 UTC), openminion 0.1.23, reader
`claude-haiku-5-5`, run on a shared host under heavy load (load average 24 to 43 on 16 cores
during the runs). Command: `followthrough sweep --live --repo openminion/openminion --format json`
(no `--draft`: nothing was drafted for this repository). Per requirement 4.10 only counts are
published here; the snapshot, readings and digest items stay in untracked folders.

Snapshot: 108 open threads (79 issues, 29 pull requests). Every snapshot made 225 GitHub requests,
all `GET`; the first returned 200/304 and took 125 s, the later ones were all 304 (ETag cache).
**Write requests to the repository across all runs: 0.**

| Run | Setup | Process wall time | `metrics.json` seconds | Model turns | Readings that passed the guard / rejected | Failed turns (timeout or provider / invalid reply) | Threads not reached | Stopped by | USD |
|---|---|---|---|---:|---|---|---:|---|---:|
| 1 | 8 workers, 8 runtimes on one SQLite file | 5 min 59 s (crashed) | not written | 16 | not written | not written | not written | crash: `sqlite3.OperationalError: database is locked` | 0.254882 |
| 2 | 8 workers, one home each, OpenMinion's 90 s turn timeout | 11 min 41 s | 670.8 | 51 | 5 / 6 | 37 / 3 | 57 | USD limit | 0.901368 |
| 3 | 4 workers, 240 s turn timeout, 16-minute start limit | 17 min 29 s | 1,017.0 | 35 | 9 / 10 (+5 from cache) | 8 / 8 | 68 | time limit | 0.473679 |
| 4 | same as run 3, second run (reading cache) | 23 min 46 s | 1,053.6 | 21 | 5 / 6 (+14 from cache) | 6 / 4 | 73 | time limit | 0.310754 |

Requirement H1 (one sweep finishes in 20 minutes, under USD 1.00, with 0 writes):

- 0 write requests: **met** in every run (225 of 225 requests were `GET`).
- USD 1.00 per sweep: **met** in every run. Run 2 stopped at the limit; 42 of its 51 turns
  failed and were booked at the USD 0.02 reserve, because a failed turn loses its token counts.
- 20 minutes: **not met.** Runs 3 and 4 stopped starting turns at minute 16 as designed, but run 4's
  process ended 23 min 46 s after it started, 6 min after `metrics.json` was written. The cause
  is not yet confirmed. Run 4 also ran next to this repository's own test suite on the same host.
- A complete sweep: **not met.** No run read all 108 threads. With the reading cache, each run
  sends only threads without a good reading to the model. After runs 2 to 4, 19 of 108 threads hold a reading
  that passed the guard.

Throughput: a reader turn alone took 27 s. Eight turns on one shared runtime took 305 s; with one
runtime each, 94.5 s (one SQLite file, before run 1). On the loaded host, 4 workers averaged 1.3
to 2.2 turns per minute, and many turns ran past 90 s.

Quote guard (H6), fresh model readings only: 6 of 11 rejected (run 2), 10 of 19 (run 3), 6 of 11
(run 4), so 22 of 41 overall (0.54). 21 of the 22 rejections were `follow_up_time_not_found`:
the reader gave a `last_follow_up_at` that matches no maintainer post in the thread. The other was
`open_request_incomplete`. Rejected readings count as `unclear` and are never cached.
Invalid replies (15 in runs 2 to 4) were text around the JSON (`reader: {...}`) or prose instead of
a reading. In one of the probes a reader replied with a refusal for lack of "an exact date" (the
runtime's freshness check, see the sandbox demo above).

Digest of run 4 (counts only): `FOLLOW_UP_DUE` 3, `READY_TO_VERIFY` 6, `NO_ACTION` 99, of which
83 were not read in that run.

Total spend on these runs and the four 8-thread probes before them: USD 2.381; spend ledger
total after F9: USD 3.233 of the USD 20.00 limit.

## Label agreement (H2)

`openminion/openminion`, 2026-11-18, openminion 0.1.23, reader `claude-haiku-5-5`, command
`followthrough agree --set dev|test --snapshot <the run 4 snapshot above>` (ADR 0011). The
snapshot was taken at 02:45 UTC, so no GitHub request was made. Measured set: open issues with
exactly one mapped status label, 76 in that snapshot (maintainer-investigation 38,
contributor-in-progress 19, awaiting-release 17, awaiting-contributor 2). Odd numbers are the dev set
(35), even numbers the test set (41). **The reader never saw the status labels.** Only counts are
published; the per-issue list stays in an untracked folder.

| Run | Issues | Read | Agree after guard | Agree as read | Not read (provider error or timeout / invalid reply) | Guard rejected | Host load average | USD |
|---|---:|---:|---|---|---|---:|---|---:|
| dev 1 | 35 | 12 | 4 (0.114 of 35; 4 of 12 read) | 6 (0.171; 6 of 12) | 23 (17 / 6) | 4 | 22 to 104 | 0.5707 |
| test 1 | 41 | 29 | 7 (**0.171** of 41; 7 of 29 read) | 12 (**0.293**; 12 of 29) | 12 (9 / 3) | 9 | 92 falling to 8 | 0.5474 |

**H2 (at least 0.80 on the test set): not met.** 0.171 after the guard and 0.293 as read, counting
unread issues as disagreements; 0.24 and 0.41 of the issues that were read. Test runs used: 1 of 2.

Test run 1, confusion table, rows = expected from the label, columns = the model's own answer:

| Expected | maintainer | contributor | release | nobody | unclear | not read | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| maintainer | 4 | 8 | 2 | 0 | 1 | 8 | 23 |
| contributor | 3 | 3 | 0 | 0 | 0 | 2 | 8 |
| release | 1 | 0 | 5 | 1 | 1 | 2 | 10 |

After the guard the same row totals hold, with the 9 rejected answers moved to `unclear`: maintainer row 1 /
7 / 2 / 0 / 5 / 8, contributor row 1 / 3 / 0 / 0 / 2 / 2, release row 0 / 0 / 3 / 1 / 4 / 2.

What the numbers say:

- The biggest disagreement: issues labelled `status:maintainer-investigation` read as waiting on
  the contributor (8 of the 15 such test issues that were read; 4 of 7 in dev). In these threads the newest
  open request is often a maintainer's question to the reporter, while the label still records an
  earlier triage decision. Neither side is always right; the label is not updated on every comment.
- The guard turned 9 of 29 fresh test readings into `unclear`; 8 of them were
  `follow_up_time_not_found` (the same reader mistake as in the live sweep, H6), so the guarded number is
  lower than the model's own.
- Not-read issues: on a host with load average up to 104 on 16 cores, many reader turns ran past the 240 s
  turn timeout. These count against the agreement here.
- Not tried: the Sonnet drafter as reader. At USD 2.00 / 10.00 per million tokens (20 times the
  reader's price) one test run would cost about USD 10, over the USD 1.00 per-run limit.
- Dev-set tuning (prompt for maintainer-investigation threads and for `last_follow_up_at`) has not
  been done yet; the second test run is kept for after it.

## Key-free demo (record and replay, H5)

`followthrough replay` (ADR 0012), synthetic fixture only, OpenMinion 0.1.23, 2026-11-18.

Recording (`replay --record -- sweep --fixture --reader model --draft`, reader `claude-haiku-5-5`,
drafter `claude-sonnet-5-5`, clean checkout, rc 0, 251.8 s):

- 83 model exchanges recorded in 67 files (1.2 MB); 8 of the files are HTTP 400 replies (see below).
- Cost of this recording: USD 0.1317 (spend ledger; reader 0.0537). An earlier recording made before
  4xx replies were saved cost USD 0.1515 and was replaced. Project total after both: USD 4.63 of 20.00.
- What the model produced, as recorded: follow-up due 2, take-over allowed 1, no action 3; the quote
  check rejected 2 readings (`follow_up_time_not_found`), 1 thread could not be read (`invalid_output`);
  3 drafts allowed by the ledger, 2 saved, 1 not saved (`invalid_output`). These are the model's real
  answers on the fixture, not the hand-written ones; the replay reproduces them, faults included.

Replay (`replay --serve`, no key in the environment):

| Run | Exchanges answered | Missed | rc | Output |
|---|---:|---:|---:|---|
| Second clean checkout on the host, same command | 83 | 0 | 0 | digest and both drafts byte-identical to the recording |
| `demo/run.sh` from `git archive` (Docker, `--network none`, read-only root) | 83 | 0 | 0 | same digest, then the 2 drafts; 47 s and 49 s with cached base images; image removed afterwards |
| `demo/run.sh replay --serve -- sweep --fixture --reader model --lang ms` | 54 | 0 | 0 | Malay digest (reader-only run is a subset of the recording) |

Public CI, cold runner (GitHub Actions run 44259212609, commit 42ae252, step "Key-free demo"): image
built in 18 s, replay finished 32 s after the step started, 83 answered, 0 missed, rc 0.

Misses fail loudly, as designed. Before the normalization rules were complete, the second checkout
missed 54 of 101 requests and exited 4, each miss with a diff to the closest recording. The diffs
showed what OpenMinion puts into prompts on its own and changes per run or per checkout: turn and
capture ids, remaining time budget and memory record ids (the "Active state" line), the working folder,
and the "Runtime Grounding" section cut at a fixed length (a different folder name moves the cut).

Finding: `claude-sonnet-5-5` rejects the forced `tool_choice` (`{"type": "tool"}`) of OpenMinion's
freshness classifier with HTTP 400 ("tool_choice: type tool and any are not supported for this model").
The runtime records `classifier_failed` and carries on, so drafts are still written. The recorder saves
such repeatable 4xx replies (not 408, 409, 429 or 5xx) so the replay takes the same path.

## Digest page (R4)

`digest.html` (ADR 0013), 2026-11-18, host Playwright, `scripts/check_page.py`. Pages checked: the
offline fixture sweep in English and in Malay (`sweep --fixture --lang en|ms`), and an English page built
from the same digest with a budget stop banner and live-style metrics (412 GitHub requests, 0 writes).

| Engine and view | Width | Schemes | Pages | Passed |
|---|---:|---|---:|---:|
| Chromium | 320 px | light, dark | 3 | 6/6 |
| Chromium | 1280 px | light, dark | 3 | 6/6 |
| WebKit, iPhone 13 device | 390 px | light, dark | 3 | 6/6 |
| WebKit, mobile | 320 px | light, dark | 3 | 6/6 |

24/24 passed: `scrollWidth <= clientWidth`, no element past the right edge, no console errors, every
text element at WCAG AA contrast or better (4.5:1, or 3:1 for large text). Screenshots at device scale 3.

The first render showed three layout faults that the checks do not measure: the repository name broke
inside a word at 390 px, a wrapped Malay section heading pushed its count to the far right at 320 px,
and the five action cards left one card alone on a row on desktop. All three were fixed (break after
`owner/`, inline count, one row of cards from 40 rem and a full-width last card on two columns) and the
24 checks were run again.

Sabotage: the English page with the soft text colour set to `#c9c3b5` and a 400 px minimum width failed
7 of 8 checks (18 low-contrast elements in each light view, `scrollWidth` 400 at 320 and 390 px); the
dark desktop view passed, as expected, because neither change touches it. `tests/test_page.py`: 10 tests
(language, counts, self-contained, no thread text, escaping, partial banner, colour tokens, CLI); removing
the escape of the repository name turns the escaping test red.

### Published page (2026-11-25)

The same English and Malay fixture pages, as published by `.github/workflows/pages.yml` (ADR 0016) at
`https://aimanmalib.github.io/followthrough/` and `/ms/`, downloaded and checked with `scripts/check_page.py`:
HTTP 200 on both paths three times 10 s apart; 16/16 passed (2 pages x Chromium 320 and 1280 px, WebKit
iPhone 13 and 320 px x light and dark): no sideways scroll, no console errors, no low-contrast text.
GitHub community profile for the repository: 100%.

## OpenMinion findings (repro)

The three scripts in `repro/`, run on the build host on 2026-11-18 (openminion 0.1.23, Python 3.12,
no model key, only 127.0.0.1 reached). Exit code 0 means the finding is still there.

| Script | Output | Exit | Wall time |
|---|---|---|---|
| `tool-datetime-argument` | `str` control: 1 handler call, `completed`; `datetime`: 0 handler calls, `failed`, reply `State machine error: RUNTIME_ERROR: Object of type datetime is not JSON serializable` | 0 | 61.7 s |
| `shared-runtime-turns-run-one-at-a-time` | 4 threads, one runtime, model answers after 0.5 s: no tools = at most 4 requests in flight, 16 requests, 9.9 s; one decorated tool = at most 1 in flight, 16 requests, 17.7 s; all 8 turns `completed` | 0 | not recorded (two runtimes boot per run) |
| `cron-run-ok-without-daemon` | `cron create` rc 0; `cron run` with no daemon rc 0, `ok: true`, state `queued`; still `queued` after 30 s; `cron pause` leaves `enabled: false` | 0 | not recorded |

- First version of the shared-runtime script, without a warm-up turn: the four concurrent first turns
  on a fresh runtime failed with `sqlite3.IntegrityError: UNIQUE constraint failed: migrations.version`
  (exit 1, nothing measured). The script now runs one turn before timing.
- First version of the cron script read the task id from the wrong level of the CLI's JSON
  (`{"data": {...}}`) and exited 1 after `cron create`; fixed before the run above.
- After each run: no `om-repro-*` temporary home left, no daemon started.
- `tests/test_findings.py` (4 tests) keeps the package consistent; sabotage (a wrong `file:line` in
  `BUILDING_BLOCKS.md`, a missing README section, a non-local URL in a script) turns 1, 1 and 1 test red.
- Upstream duplicates searched on 2026-11-18 (`gh issue list --state all --search`, read-only): no
  existing issue for the three findings; related closed #371 and #617, open #677, #720, #726, #774.
- `fact-extraction-timeout-dropped`, added 2026-12-18 (UTC) on openminion 0.1.27 and on upstream `dev` at
  `fb0095b2` (same output): with `brain.auto_fact_extraction.timeout_seconds = 5` and a local endpoint that is
  silent for 45 s on the extraction request, the agent's own request started 46.5 s into the turn (0.1.27; 46.8 s on
  `dev`); with extraction off, 1 to 3 s. Exit 0. The runtime's `context.phase_hints.filtered` event for `reflect`
  lists `structured_timeout_seconds`. Upstream search on 2026-12-18 (`gh search issues`, read-only): open #634 covers
  the same setting at the transport layer and #746 its default; no issue names the dropped hint.
- Cortensor Portal diagnostic, 2026-12-18 13:31 UTC, one turn (typed tool arguments probe, `cortensor-portal`,
  `oss-20b`, 480 s): extraction request sent with a 477 s timeout, HTTP 504 `router_timeout` after 438 s; the agent's
  own request, 39 s left, HTTP 503 `router_capacity_full` after 4 s. No charge (free preview). Compared with the open
  Portal and router issues: #1257 (forced `submit_output`, HTTP 502 tool contract) has the same request shape and a
  different code; #888 (retries off for the Portal) matches, one request each; #1211, #1253 and #1030 concern the
  direct router adapter, which this preset does not use.
- Cortensor Portal with automatic fact extraction off, 2026-12-18 17:49 to 19:11 UTC, openminion 0.1.27
  (`cortensor-portal-facts-off`: `brain.auto_fact_extraction.enabled = false`, `oss-20b`, 480 s, one request at a
  time): tool probes 0 of 9 (HTTP 504 `router_timeout` 8 times at 437 to 439 s, HTTP 502
  `model_tool_contract_violation` once at 175 s; no forced `submit_output` request sent); real readings 0 of 3 (first
  tool call answered on all 3, then HTTP 502 on the forced `submit_output`). No `router_capacity_full`, so no run
  was repeated. No charge. Table and codes: `LEARNED.md`, Cortensor Portal; raw: `docs/provider-matrix.json`.

## Demo video

Second cut, 2026-12-16, made from the terminal recordings listed in "Recorded runs for the demo video". The script is
`video/skrip.json` and the build record, with the SHA-256 of the file, is `video/JANA.json`. Measured on the final file
with `ffprobe` and `ffmpeg ebur128`:

| Check | Result |
|---|---|
| Duration (video / audio) | 156.3 s / 156.3 s |
| Picture | 1920x1080, 30 fps, H.264 |
| Integrated loudness | -16.5 LUFS |
| True peak | -2.8 dBTP |
| Model-backed run on screen | from 20 s: the live sweep of `openminion/openminion`, with its own clock and counters |
| Captions | burned in below the picture area (English), plus a sidecar `.srt` with 66 cues |
| Transcript against the script | 381 words each, match ratio 0.974 |
| Music | none |

How the recordings are shown:

- The terminal text and its order come from the recordings. Waiting time is shortened, and the current speed ("54x
  speed", "real speed") is printed on the terminal at every moment.
- Panels marked "excerpt" leave out some printed lines. The large counters repeat numbers from the same output.
- The quote scene is a drawing of the saved reading and the sandbox comment, not a screen capture.
- The screen says when thread text is invented, the clock is moved, a quote is edited by hand, or an answer is typed
  by the recording script.

The first cut (2026-11-18, shortened 2026-12-09, 115.3 s) is replaced: it showed recorded readings and captures, but no
model-backed run. The new cut (156 s) is published, unlisted: https://youtu.be/8ccccZDRquY.

On 2026-12-17 (UTC) a 154 s cut replaces the 156 s one (sha256 `6772f7968e2e6a0ef736db53be5c0403f074f9d7cf39136b9bff2a188b4745d6`,
1920x1080, -16.5 LUFS, -2.8 dBTP, measured in `video/JANA.json`). Its first 31 s show the frozen 17 December result and one
thread traced to its pull request, with names and titles blurred; the rest reuses the same recorded runs. Transcript against
the script: match ratio 0.96 (the difference is how numbers are spelled). Published unlisted: https://youtu.be/-dhE8pWmJqM.

## Release

`v1.0.0`, tag on commit 06bcab0, published 2026-11-18 11:35 UTC (notes: `RELEASE.md`).

| Check | Result |
|---|---|
| Public CI on the tagged commit (GitHub Actions run 44295146190) | success: 287 passed, offline; key-free demo step 83 answered, 0 missed |
| `git archive v1.0.0` into an empty folder, then `demo/run.sh` on the build host | rc 0 in 71 s (image build included, host load average about 30); 83 answered from recordings, 0 missed; digest, then 2 drafts; last digest line "Readings rejected by the quote check: 2. Threads that could not be read: 1."; no demo image left afterwards |
| `followthrough --version` | `followthrough 1.0.0` |

The demo guide `demo/README.md` budgets about 3 minutes for steps 1 to 3 (run, digest, drafts) and about 2 minutes
for step 4 (approval on your own repository), which is not part of the offline demo; the measured approval run is
in "Sandbox approval demo" above.

`v1.1.0`, tagged on 2026-12-16 on the commit that adds this paragraph (notes: `RELEASE.md`; changes: `CHANGELOG.md`).
Depot CI on that change: **391 passed** in 41.46 s, offline. `followthrough --version` prints `followthrough 1.1.0`, and
the fixture digest footer reads "followthrough 1.1.0 · built on the OpenMinion SDK" (English) and "followthrough 1.1.0 ·
dibina atas SDK OpenMinion" (Malay). `scripts/shots.py` took the hero screenshots, the preview card and, new in this
release, the two README screenshots again from the built fixture site in WebKit; the hero WebP files and the card came
out byte-identical to the committed ones, the two README images changed.

`v1.2.0`, tagged on 19 December 2026 (UTC) on the commit that adds this paragraph (notes: `RELEASE.md`; changes:
`CHANGELOG.md`). Depot CI on that content: **645 passed** in 53.47 s, offline. The key-free replay of the fixture sweep from a
`git archive` of that content, with no key in the environment (`replay --serve -- sweep --fixture --reader model
--draft`, the command `demo/run.sh` runs in its image): 86 answered from recordings, 0 missed, rc 0, 4 drafts saved, and
the digest footer reads "followthrough 1.2.0 · built on the OpenMinion SDK".

## Feature freeze measurement

2026-11-21, ADR 0015. The newest `openminion` release on PyPI was **0.1.23**, the pinned version, so there was no
upgrade; every number below is on 0.1.23 with reader `claude-haiku-5-5`, on the shared build host (load average
12 to 25 on 16 cores during the runs).

| Check | Result |
|---|---|
| Offline suite on Depot CI (`scripts/gerbang-ujian.sh`, commit 9048055) | 290 passed in 35.1 s |
| `repro/tool-datetime-argument/repro.py` | rc 0 (finding still present): a `datetime` parameter makes the run fail with "Object of type datetime is not JSON serializable"; the `str` control completes. 67 s |
| `repro/shared-runtime-turns-run-one-at-a-time/repro.py` | rc 0 (still present): 4 threads on one runtime, most model requests in flight at once = 4 without tools, 1 with a decorated tool (11.7 s against 22.9 s). 91 s |
| `repro/cron-run-ok-without-daemon/repro.py` | rc 0 (still present): `cron run` reports success while the run stays `queued` 30 s later with no daemon. 187 s |

### Live sweep, run 5 (H1)

`followthrough sweep --live --repo openminion/openminion --format json`, started 13:03 UTC, same setup as runs 3
and 4 above (4 workers, 240 s turn timeout, no new turn after minute 16), with the reading cache from those runs.
Only counts are published.

| Measure | Result |
|---|---|
| Open threads in the snapshot | 134 |
| GitHub requests | 347, all `GET` (230 returned 200, 117 returned 304). **Write requests: 0** |
| Process wall time | 18 min 21 s (`metrics.json`: 1,007.9 s) |
| Model turns | 31: 16 passed the guard, 7 rejected by the guard, 8 invalid replies |
| Threads with a reading | 32 (23 fresh, 9 from cache) |
| Threads not read | 102 (94 not reached before minute 16, 8 invalid replies) |
| Stopped by | time limit ("no new model turn starts after minute 16.0") |
| USD | 0.346209 (1,075,590 input and 77,300 output tokens; 10 turns estimated from characters) |
| Exit code | 3 (digest written, sweep stopped early) |

Requirement H1: 0 writes **met**; under USD 1.00 **met**; process ended within 20 minutes **met in this run**;
a complete sweep **not met** (32 of 134 threads read). Quote guard (H6) on fresh readings: 7 of 23 rejected (0.30),
all 7 `follow_up_time_not_found` (one also `open_request_incomplete`). Runs 2 to 5 together: 29 of 64 rejected
(0.45), 28 of them `follow_up_time_not_found`.
Digest counts: `FOLLOW_UP_DUE` 4, `READY_TO_VERIFY` 3, `NO_ACTION` 127, of which 102 were not read.

### Label agreement, test run 2 (H2)

`followthrough agree --set test --snapshot <the run 5 snapshot>`, status labels hidden, no tuning since test
run 1 (the dev set was not re-read). The newer snapshot has 49 test-set issues (41 in run 1). Wall time 1,021.8 s.

| Run | Issues | Read | Agree after guard | Agree as read | Not read (provider error or timeout / invalid reply) | Guard rejected | USD |
|---|---:|---:|---|---|---|---:|---:|
| test 2 | 49 | 37 | 10 (**0.204**) | 17 (**0.347**) | 12 (5 / 7) | 16 | 0.6448 |

Confusion table, model's own answer (rows = expected from the label):

| Expected | maintainer | contributor | release | nobody | not read | Total |
|---|---:|---:|---:|---:|---:|---:|
| maintainer | 6 | 6 | 0 | 2 | 7 | 21 |
| contributor | 6 | 2 | 0 | 0 | 2 | 10 |
| release | 5 | 0 | 9 | 1 | 3 | 18 |

**H2 (at least 0.80 on the test set): not met**, in both test runs (0.171 and 0.204 after the guard). Test runs
used: 2 of 2; a third is refused. Of the 16 guard rejections, 12 were `follow_up_time_not_found`.

Spend ledger total after these runs: USD 5.63 of the USD 20.00 limit.

## SDK 0.1.27

2026-12-15, 22:00 to 22:30 UTC, ADR 0018. Pin raised from 0.1.23 to **0.1.27**, the newest release on
PyPI that day. Build host, load average 10 to 28 on 16 cores.

**What broke first.** The offline suite on 0.1.27 with no other change: 8 failed, 331 passed. Two reader tests (the local
stand-in for the model API did not answer the closure judge), five memory tests (expired records are now left out,
which the tests had locked as a gap) and the explicit-tool-request test.

**Repro scripts**, no model key, exit 0 = the finding is still there:

| Script | Output on 0.1.27 | Exit | Wall time |
|---|---|---:|---:|
| `tool-datetime-argument` | `str` control: 1 handler call, `completed`, reply `done`; `datetime`: 0 handler calls, `failed`, `Object of type datetime is not JSON serializable` | 0 | 18.5 s |
| `shared-runtime-turns-run-one-at-a-time` | 4 threads, 16 requests each: no tools = at most 4 in flight, 4.8 s; one decorated tool = at most 1 in flight, 11.2 s; all turns `completed` | 0 | 34.6 s |
| `cron-run-ok-without-daemon` | `cron run` with no daemon: rc 0, `ok: true`, `queued`; still `queued` after 30 s | 0 | 65.6 s |

Control case: in a first run the `str` control's handler ran, but the turn ended with "closure judgment unavailable" and
`run_state` still said `completed`. The local stand-in now answers the closure judge, and the control ends with
`done`. The table shows the second run.

**Recording the demo again** (`replay --record -- sweep --fixture --reader model --draft`, clean checkout, rc 0 both times):

| Recording | Messages | Threads not read | Rejected by the quote check | Drafts saved | Exchanges | USD booked |
|---|---|---:|---:|---:|---:|---:|
| first, thrown away | as on 0.1.23 | 4 of 6 | 1 | 1 of 1 | 46 | 0.1116 |
| second, in `fixtures/recorded/` | sentence on one line, `task_update` left out | 1 of 6 | 2 | 3 of 3 | 82 | 0.1088 |

In the first recording, 3 of the 4 unread threads (101, 103, 106) ended right after the first tool call: the
runtime's event log has exactly 3 `invalid_or_missing_update` rejections. The same log for the live sweep of
2026-12-15 21:23 UTC (on 0.1.23) has 1, so this explains 1 of its 9 failed turns, not most of them. Thread 105 failed in both
recordings because the model gave "next release" as a date.

All 4 drafter turns ended "unverified" (the judge got HTTP 400 from `claude-sonnet-5-5`). Their drafts came from the
typed tool call and passed our own checks. Each was booked at the reserve of USD 0.02, not at its real cost.

**Replay** of the second recording, no key:

| Run | Answered | Missed | rc | Output |
|---|---:|---:|---:|---|
| Another folder on the host | 82 | 0 | 0 | `digest.md` and all 3 drafts byte-identical to the recording; `digest.html` differs only in the measured time; 36 s |
| `demo/run.sh` (Docker, `--network none`) | 82 | 0 | 0 | same digest, then the 3 drafts; 79 s with the image build |

**Approval gate**, live on the project's own sandbox repository, `claude-haiku-5-5`, issue #2:

| Answer | Exit code | Comments (before -> after) | Write requests | USD |
|---|---:|---|---:|---:|
| `deny` | 0 | 1 -> 1 | 0 | 0.0009 |
| `allow_once` | 0 | 1 -> 2 | 1 | 0.0023 |

The posted comment is byte-identical to the draft. Offline, a model that rewrites the body changes nothing: the
approver sees, and GitHub gets, the approved text. Putting the old "Call post_comment ..." message back turns 2 tests red.

**Diagnostics and scheduling**, no key: the echo turn check is ok (23 ok, 3 warnings, 0 failures); the scheduling proof
passed in 44 s, the run finished 0.6 s after it started, the daemon was gone afterwards. Delivery still ends
`cron_delivery_failed` without a target.

**Memory** (`tests/test_memory_gap.py`, same script on three versions): with one record past `expires_at`, `list` and the
key lookup return it on 0.1.23 and leave it out on 0.1.24 and 0.1.27.

Spend for this work: USD 0.2236. Ledger total: USD 6.30 of 20.00.

## Daily sweeps (15 to 19 December 2026, UTC)

One read-only live sweep a day of `openminion/openminion`, reader `claude-haiku-5-5`, command
`followthrough sweep --live --repo openminion/openminion --format json` (no `--draft`: nothing is drafted for this
repository). Dates and start times are UTC. "Sweep day" is the calendar day in Malaysia (UTC+8) that each daily
sweep belongs to; it names the sweep and is not used as a date elsewhere. Numbers come from the `metrics.json` and
`telemetry.json` of each run; only counts are published.

**Coverage: how each open thread was decided.** Every thread is counted once, so the seven columns from "label" to
"not reached" add up to the open threads. "Pull request activity" is the rule from ADR 0027 (an open pull request is
decided from its own timeline); it did not exist before the 17 December 18:21 run, shown as "–".

| Start (UTC) | Sweep day (UTC+8) | Rules | Open threads | Label or release rule | Pull request activity | From cache | New valid readings | Rejected by the guard | Failed turns | Not reached | Decided |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 2026-12-15 21:23 | 2026-12-16 | old rule: the issue alone, every thread needs a reading | 403 | 0 | – | 11 | 23 | 13 | 9 | 347 | 34 (8.4%) |
| 2026-12-17 02:43 | 2026-12-17 | label first, linked pull requests read (commit b5daba0) | 431 | 240 | – | 49 | 12 | 11 | 3 | 116 | 301 (69.8%) |
| 2026-12-17 18:21 | 2026-12-18 | as above, and open pull requests decided from their own activity (commit 2d9b8c8) | 471 | 275 | 123 | 62 | 10 | 1 | 0 | 0 | 470 (99.8%) |
| 2026-12-17 18:33 | 2026-12-18 (repeat) | same code, run again once because a reading was rejected | 472 | 275 | 123 | 72 | 2 | 0 | 0 | 0 | 472 (100.0%) |
| 2026-12-18 22:36 | 2026-12-19 | same decision rules (commit 2b25d32) | 492 | 298 | 125 | 62 | 7 | 0 | 0 | 0 | 492 (100.0%) |

**The run itself.**

| Date | Start (UTC) | followthrough | OpenMinion SDK | Follow up / take over / maintainer reply / verify / no action | Ready to verify: in digest / in snapshot | Model turns: valid / rejected / failed | USD | Minutes | Host load | GitHub requests | Non-GET requests |
|---|---|---|---|---|---|---|---:|---:|---|---:|---:|
| 2026-12-15 | 21:23 | 1.0.0 | 0.1.23 | 4 / 0 / 0 / 5 / 394 (old rule) | 5 / 68 | 23 / 13 / 9 | 0.448406 | 17.0 | 8 to 29 | 693 | 0 |
| 2026-12-17 | 02:43 | 1.1.0 + b5daba0 | 0.1.27 | 17 / 1 / 18 / 68 / 327 | 68 / 68 | 12 / 12 / 4 | 0.305519 | 20.1 | 11 to 37 | 872 | 0 |
| 2026-12-17 | 18:21 | 1.1.0 + 2d9b8c8 | 0.1.27 | 19 / 1 / 30 / 68 / 324 | 68 / 68 | 10 / 2 / 1 | 0.126091 | 7.1 | 18 to 36 | 975 | 0 |
| 2026-12-17 | 18:33 | 1.1.0 + 2d9b8c8 | 0.1.27 | 19 / 1 / 30 / 68 / 325 | 68 / 68 | 2 / 0 / 1 | 0.036880 | 4.4 | 15 to 24 | 976 | 0 |
| 2026-12-18 | 22:36 | 1.1.0 + 2b25d32 | 0.1.27 | 21 / 1 / 33 / 68 / 341 | 68 / 68 | 7 / 0 / 1 | 0.089269 | 12.5 | 9 to 27 | 993 | 0 |

How to read the columns:

- "Decided" = label or release rule + pull request activity + from cache + new valid readings. "No action" includes the threads that were not
  read (failed turns and not reached), so it is not a count of threads that were checked and found quiet.
- A thread whose reading was rejected or failed still counts as decided by label when it carries one mapped status
  label. That is why the second table can show one more rejected and one more failed turn than the first.
- "Ready to verify" is decided from the awaiting-release label and a merged pull request in the latest release, not
  from the model's answer. "In snapshot" counts every open thread that meets that rule. "In digest" counts the ones
  the sweep reported; the old rule applied it only after a thread had been read.
- Minutes are for the whole process. Host load is the lowest and highest 1-minute load average on 16 cores.
- The 2026-12-15 row is as measured that day and is not recomputed with the new rules. The two rows differ in rules,
  package and SDK version, so the change between them is not the effect of one of these alone.

2026-12-15 (21:23) is the baseline, on the v1.0.0 sweep code. 34 of 403 open threads (8.4%) had a valid reading, so a complete
sweep was **not met**. 45 model turns ran before the sweep stopped starting new ones at minute 16 (exit code 3, digest
written). The quote check rejected 13 of 36 fresh readings (23 valid + 13 rejected). All 13 guard rejections were `follow_up_time_not_found` (one also `open_request_quote_not_found`), and all
9 failed turns were invalid replies. 63 threads that the label rule could already decide were missing from the digest.
All 693 GitHub requests were `GET`. Spend ledger total after this run: USD 6.07 of the USD 20.00 limit.

2026-12-17 (02:43) is the first daily sweep that reads the pull requests linked to a waiting thread (ADR 0026): 69 threads were
looked at again that way. A complete sweep is still **not met**: 116 threads were not reached and 14 more have no usable
reading (11 rejected, 3 failed). 28 model turns ran before the sweep stopped starting new ones (exit code 3, digest
written). The quote check rejected 12 of 24 fresh readings: 11 `follow_up_not_maintainer`, 1 `open_request_incomplete`.

An earlier attempt the same day (02:15 UTC, commit 3aece86) read for 20 minutes and then stopped with an error before its
digest was written: the text for "the contributor acted last" asked for a date that the decision did not carry. It
cost USD 0.282625 and has no row above. Commit b5daba0 fixes the text, and a test prints every decision of the
16 December fixture in both languages. The 16 valid readings of that attempt were already saved, so they are part of the
49 "from cache"; without them the 02:43 run would have had 16 fewer. Spend ledger total after both: USD 9.78 of the
USD 20.00 limit.

2026-12-17 18:33 is the result to publish: the page, the READMEs and the video use (or will use) this run.
Both runs of 17 December started in the evening (UTC). Each finished by itself (exit code
0), well inside 20 minutes and USD 1.00, and every GitHub request was a `GET`. The first run (18:21) decided 470 of 471
open threads: the quote check rejected 2 of 12 fresh readings (1 `follow_up_not_maintainer`, 1
`open_request_incomplete`), and one of those two threads had no label to fall back on. As planned for a rejected
reading, the sweep ran once more. The repeat reused the 10 good readings from the cache, read the rest again, and
decided all 472 open threads (one more was open by then): 275 by label, 123 from pull request
activity, 72 from cached readings and 2 from new readings, with no rejection. So a complete sweep is **met** for the
first time, on the repeat; the first run alone missed it by one thread. 397 of the 472 threads were decided without a
model turn. One model turn failed in the repeat; a label or pull request rule still decided its thread.
Spend ledger total after both: USD 10.45 of the USD 20.00 limit.

2026-12-18 22:36 is the fourth daily sweep. It does not replace the published result: the 18:33 run already decided
every open thread, so the page and the READMEs keep that run, and this row only records the next day. It finished by
itself (exit code 0) inside 20 minutes and USD 1.00, and every GitHub request was a `GET`. 492 threads were open (20
more than at 18:33), and all 492 were decided: 298 by label, 125 from pull request activity, 62 from cached readings
and 7 from new readings, with no rejection. 422 of the 492 threads were decided without a model turn. One model turn
failed; a label or pull request rule still decided its thread. Commits after 2d9b8c8 moved the decision code into its
own module and added the result page and the in-browser check; the decision rules are the same. Spend ledger total
after this run: USD 11.00 of the USD 20.00 limit.

## Open pull requests (17 December 2026)

Open pull requests are decided from their own timeline, and only a maintainer's last message is read (ADR 0027). Two
trial sweeps of `openminion/openminion` on the code before its commit, followthrough 1.1.0, OpenMinion SDK 0.1.27. They are not daily
sweeps: the published daily result stays in the table above. Numbers come from each run's `metrics.json`.

| Start (UTC) | GitHub reads | Open threads | Decided | Rejected by the guard | Failed | Not reached | Model turns | USD | Minutes | GitHub requests | Non-GET |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 05:56 | one at a time | 436 | 429 (98.4%) | 0 | 4 | 3 | 0 | 0 | 17.8 | 1157 | 0 |
| 06:20 | four at a time | 441 | 440 (99.8%) | 1 | 0 | 0 | 17 | 0.156638 | 11.7 | 948 | 0 |

- The first run spent its 16 minutes before the model cut-off on GitHub requests, so no model turn started (exit code 3).
  Its "failed" count includes 3 pull requests whose last message was not reached; the code now counts those as not reached.
- The second run finished by itself (exit code 0): 249 threads decided by label, 119 from pull request activity, 61 from
  cached readings and 11 from new readings. One reading was rejected by the quote check, so this is not yet every thread.
- Both runs reused cached readings, and 19 last messages had been read while building the fixture (USD 0.082, 0.081 and
  0.085 for its three runs). A first sweep of a new repository makes more model turns than these two.

## Follow-up quote and label first (ADR 0019)

**Dev set only.** `followthrough agree --set dev --snapshot <the 2026-11-18 02:45 UTC snapshot>`, the same 35 issues as
dev run 1 above. Reader `claude-haiku-5-5`, openminion 0.1.27, run on 2026-12-15 and 16 (UTC). The reader never saw the
status labels. The test set was not read for this change. Run 2 is the code before ADR 0019. Runs 3 to 5 are the new
code, each with a different wording of the follow-up instruction. Run 5 is the wording that is kept.

| Run | Code and prompt | Read | Agree after guard | Agree as read | Not read (provider error / invalid reply) | Guard rejected (cause) | Host load | USD |
|---|---|---:|---|---|---|---|---|---:|
| dev 2 | before: the reader copies the follow-up's `created_at` | 30 | 14 (0.400) | 17 (0.486) | 5 (1 / 4) | 8 (all `follow_up_time_not_found`) | 42.7 then 11.8 | 0.4144 |
| dev 3 | the reader quotes the follow-up, the code dates it | 26 | 12 (0.343) | 15 (0.429) | 9 (2 / 7) | 8 (all `follow_up_not_maintainer`) | 9.1 then 8.7 | 0.4461 |
| dev 4 | as 3, and "a contributor post is never a follow-up" | 27 | 11 (0.314) | 14 (0.400) | 8 (2 / 6) | 8 (all `follow_up_not_maintainer`) | 38.7 then 14.1 | 0.4185 |
| dev 5 | as 4, and a follow-up only when waiting on the contributor | 28 | 13 (0.371) | 17 (0.486) | 7 (2 / 5) | 6 (5 `follow_up_not_maintainer`, 1 `open_request_incomplete`) | 20.1 then 54.7 | 0.3969 |

Agreement counts unread issues as disagreements, as above. Host load is the 1-minute load average on 16 cores at the
start and the end of the run.

What the numbers say:

- The old rejection is gone. With the time taken from the quoted post, no reading was rejected for a wrong time in
  runs 3 to 5.
- A new one took its place. The model quoted a contributor's post as the follow-up, mostly in issues it read as
  waiting on the maintainer. Each such reading is rejected, as the guard rejects any false claim. Telling the
  model when a follow-up applies lowered these rejections from 8 to 5.
- **Agreement did not improve.** Run 5 agrees on 13 issues after the guard, run 2 on 14. Both agree on 17 as read.
  Between runs, 5 to 9 issues were not read at all, which is larger than the difference. In every run, 3 of the
  readings rejected only for the follow-up had the label's answer as read.
- The largest disagreement is unchanged: issues labelled `status:maintainer-investigation` read as waiting on the
  contributor (6 of 15 in run 5).

**Label first in the sweep** (`scripts/label_first_effect.py`, no model call). The 2026-12-15 21:24 UTC live snapshot (403 open
threads) and the 34 readings in the reading cache, each thread decided with `label_first` off and on:

| `label_first` | Follow up | Take over | Maintainer reply | Ready to verify | No action | Not read | Decided by: label / reading |
|---|---:|---:|---:|---:|---:|---:|---|
| off (before) | 4 | 0 | 0 | 5 | 394 | 369 | 0 / 34 |
| on | 27 | 0 | 25 | 68 | 283 | 121 | 271 / 11 |

271 of the 403 open threads carry exactly one mapped status label. With the label first, the digest lists 120
threads instead of 9 from the same readings, and threads that could not be read fall from 369 to 121. Each of those
271 lines says that the label decided who waits. Dates for the label-only threads come from post times in the
snapshot.

**Recording the demo again** (the prompts and the `submit_reading` tool changed, so the old recordings no longer
matched; `replay --record -- sweep --fixture --reader model --draft` in a clean copy of the working tree, rc 0, host
load 23 to 48): 95 exchanges, all 6 threads read, 1 reading rejected by the guard (#106), 4 drafts saved, USD 0.1316.
The fixture's one mapped label (`status:awaiting-release` on #105) now shows as decided by the label.

**Replay** in the same copy after deleting `state/` and `out/`, with no key: 95 answered, 0 missed, rc 0, the same
digest and the same 4 draft files; 147 s on the loaded host.

Spend for this section: USD 1.8075 (four dev runs USD 1.6759, recording USD 0.1316).

## Label agreement, third test run

`followthrough agree --set test --snapshot <the 2026-11-18 02:45 UTC snapshot>` on 2026-12-16 (UTC), openminion 0.1.27,
reader `claude-haiku-5-5`, the code and prompt of ADR 0019 (dev run 5 wording). Status labels hidden. **These are the same
41 test issues as test run 1, read a second time**, after the prompt was tuned on the dev set only (ADR 0020). Test run 2
used a newer snapshot with 49 issues. Wall time 862 s; host load (1 minute, 16 cores) 15.8 at the start and 41.7 at the end.

| Run | Code | Issues | Read | Agree after guard | Agree as read | Not read (provider error or timeout / invalid reply) | Guard rejected | USD |
|---|---|---:|---:|---|---|---|---:|---:|
| test 1 (2026-11-18) | v1.0.0, openminion 0.1.23 | 41 | 29 | 7 (**0.171**) | 12 (**0.293**) | 12 (9 / 3) | 9 | 0.5474 |
| test 3 (2026-12-16) | ADR 0019, openminion 0.1.27 | 41 | 26 | 8 (**0.195**) | 12 (**0.293**) | 15 (10 / 5) | 8 | 0.5624 |

Test run 3, confusion table, model's own answer (rows = expected from the label):

| Expected | maintainer | contributor | release | nobody | unclear | not read | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| maintainer | 5 | 7 | 0 | 1 | 1 | 9 | 23 |
| contributor | 2 | 2 | 0 | 1 | 0 | 3 | 8 |
| release | 0 | 0 | 5 | 2 | 0 | 3 | 10 |

After the guard the same row totals hold, with the rejected answers moved to `unclear`: maintainer row 2 / 5 / 0 / 1 / 6 / 9,
contributor row 0 / 2 / 0 / 1 / 2 / 3, release row 0 / 0 / 4 / 2 / 1 / 3.

Guard rejections (8): 4 `follow_up_not_maintainer`, 2 with `follow_up_quote_not_found` (one also
`open_request_quote_not_found`), 1 `open_request_incomplete`, 1 `eta_incomplete`. None was `follow_up_time_not_found`,
which caused 8 of the 9 rejections in test run 1. In 4 of the 8 the rejected answer was the label's answer.

What the numbers say:

- **H2 (at least 0.80 on the test set): not met.** After the guard 0.195, up from 0.171; as read 0.293, the same as test
  run 1. The change is one issue out of 41, smaller than the run-to-run noise of unread issues.
- Unread issues decide the number. 15 of 41 were not read (10 provider errors or timeouts on a host whose load rose to
  41.7, 5 invalid replies). On the 22 issues read in both runs, agreement as read went from 9 to 11 and after the guard
  from 6 to 8.
- The largest gap is unchanged: issues labelled `status:maintainer-investigation` read as waiting on the contributor
  (7 of the 14 such issues that were read).
- Test runs used: 3 of 3. There is no fourth run (ADR 0020).

Spend ledger total after this run: USD 8.67 of the USD 20.00 limit.

## Coverage and reader turns (ADR 0021)

**What reaches the model.** The key-free demo (`followthrough replay --serve -- sweep --fixture --reader model --draft`,
no key, 2026-12-16): #105 has its fix in the latest release and is no longer sent to the model. 86 recorded answers
used instead of 95, 0 missed, 5 reader turns instead of 6, booked USD 0.031594 instead of 0.051594 (the old run
booked #105's invalid reply at the USD 0.02 reserve). Same digest (3 follow up, 1 maintainer reply, 1 ready to
verify, 1 no action) and the same 4 drafts. `metrics.json` coverage for the fixture: 5 of 6 (0.8333): 4 new
readings, 1 decided by label (#105), 1 rejected by the guard (#106).

On the 2026-12-15 21:24 UTC live snapshot, 271 of the 403 open threads carry one mapped status label (section above). For 27 of
them the label alone would give a follow-up; those are read first, because a label does not show a date the contributor
promised (`[sweep] read_before`). So at most 159 threads still need a model turn (132 without a mapped label, plus 27).
That is a count from the snapshot; the 17 December 02:43 row in "Daily sweeps" measures it.

**Turn profile** (`uv run python scripts/turn_profile.py`, 2026-12-16 02:11 and 02:15 UTC, followthrough package 1.0.0
with this change, openminion 0.1.27, Python 3.12.16, build machine with load average 0.4 to 1.4). The real reader code on
the fixture, each of the 5 threads the model reads repeated 4 times in its own session (20 turns per run). Every model
answer is replayed from `fixtures/recorded/` after a 4.5 s hold, which stands in for the provider (a live turn alone
took 27 s for about 6 model calls, section Live sweep). No key, no network, no spend.

| Workers | Turns | Returned a reading | Failed (240 s timeout) | Wall time | Turns per minute | Readings per minute | Turn median / max | Model requests in flight: mean / max |
|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1 | 5 | 5 | 0 | 193.6 s | 1.55 | 1.55 | 41.1 s / 41.3 s | 0.98 / 1 |
| 4 | 20 | 20 | 0 | 454.5 s | 2.64 | 2.64 | 42.0 s / 234.6 s | 1.67 / 4 |
| 6 | 20 | 17 | 3 | 413.9 s | 2.90 | 2.46 | 41.4 s / 231.3 s | 1.81 / 7 |
| 8 | 20 | 14 | 6 | 309.7 s | 3.87 | 2.71 | 41.2 s / 185.7 s | 2.25 / 12 |

One turn, alone: 41.1 s, of which 37.8 s waiting for the model (92 %), 1.4 s of CPU (3.5 %), and 8.4 model calls plus
2.8 tool calls. Without the hold (`--latency-ms 0`), 2 and 8 workers both ran 66.6 turns per minute at 1.0 to 1.3 s
of CPU per turn, so CPU is not what limits a sweep.

**Repeated three times** (2026-12-16, 03:13 to 04:10 UTC, the same script with `[profile] repeats = 3`, runs interleaved
4, 6, 8, 4, 6, 8, 4, 6, 8; a lab machine with 4 CPUs given to the job, load average 0.1 to 4.7 before each run; this
change's code, openminion 0.1.27, 4.5 s hold, 20 turns per run, 0 replay misses in every run):

| Workers | Runs | Readings per minute: lowest / median / highest | Failed turns (240 s timeout), each run | Model requests in flight: mean, each run |
|---:|---:|---|---|---|
| 4 | 3 | 2.62 / 2.85 / 2.86 | 0, 0, 0 | 1.81, 1.65, 1.80 |
| 6 | 3 | 2.47 / 2.68 / 2.84 | 2, 3, 3 | 1.98, 1.81, 1.96 |
| 8 | 3 | 2.68 / 3.15 / 3.45 | 4, 2, 6 | 2.36, 2.36, 2.22 |

What the numbers say:

- **The ranges overlap, and the earlier single runs were mostly noise.** The first table had one run per setting
  (2.64, 2.46, 2.71). Over three runs each, 8 workers gave the highest median (3.15 against 2.85 with 4, about 10 %
  more), with a range from 2.68 to 3.45; 6 workers were not better than 4. Three runs are too few to say that 8 workers
  read more, or that they do not.
- **What is clear is the timeouts.** 4 workers: 0 failed turns in 60. 6 workers: 8 in 60. 8 workers: 12 in 60. On a
  live sweep each failed turn is booked at the USD 0.02 reserve and the thread stays unread. `max_concurrency` stays
  4 for that reason, not because readings per minute are shown to be equal.
- **The workers do not overlap their model calls much.** With 4 to 8 workers, on average 1.65 to 2.36 model requests
  were in flight. Most turns take about as long as a turn alone (median 41 to 51 s, one run 83 s), while a few wait
  until close to the timeout. Where inside the runtime the turns wait is not identified; these runs measure the effect
  only.
- The live baseline of 2.8 turns per minute with 4 workers (2026-12-15 21:23 UTC daily sweep) is in the same range as these
  replayed runs.

## Recorded runs for the demo video

Recorded on 2026-12-16, 06:17 to 06:44 UTC, at commit 40757fc (v1.1.0 plus the progress lines), openminion 0.1.27, reader
`claude-haiku-5-5`. Each run is a terminal recording with its real timing. Numbers come from each run's `metrics.json`,
`digest.json` or printed output.

| Run | Result |
|---|---|
| Live read-only sweep of `openminion/openminion` (06:22 to 06:40) | 405 open threads, 705 GitHub requests, 0 not GET; USD 0.246; 17 min 18 s; stopped at the time limit (exit code 3) |
| Sweep of the private sandbox with `--draft` | 4 threads: 2 read, 2 from cache; 2 drafts saved, 2 held back by the ledger; USD 0.015 for reading |
| The same sandbox sweep again | 0 model turns, 0 drafts, 4 held back |
| `followthrough post`, answer `deny` | comments 1 -> 1, 0 write requests |
| `followthrough post`, answer `allow_once` | comments 1 -> 2, 1 write request; the comment equals the saved draft |
| A saved reading with one word of its quote edited by hand | rejected by the quote check, no action; the unedited reading gives a follow-up |
| `repro/tool-datetime-argument` | `str`: handler called once; `datetime`: 0 calls, run failed |
| `repro/cron-run-ok-without-daemon` | exit code 0, `ok` true, still `queued` after 30 s |

Coverage of the live sweep: **283 of 405 open threads (69.9 %)** had a decision. The parts are 12 new readings, 24 from
cache and 247 decided by a maintainers' label. The other 122 are 2 readings rejected by the quote check, 1 failed turn
and 119 threads not reached. Complete coverage was **not met**. Of 20 finished reader turns, 12 were valid, 2 were
rejected and 6 failed; 5 of those 6 threads had a label that still decided them. This is an extra sweep, not a row of
the daily table.

What to know when watching:

- Fetching the threads took 8.5 of the 17.3 minutes, on a busy shared host. That left less time for reading.
- The sandbox threads are invented text, and `--now` moves the rules' clock 8 days forward.
- The answers `deny` and `allow_once` were typed by the recording script after the prompt appeared.
- The recorded digest said "405 open threads read". That was wrong, and the line is fixed in the commit after the
  recording; the counts did not change.

## Upstream performance questions (2026-12-16)

Two findings rewritten as questions for OpenMinion (not bug reports), re-run on 0.1.27 before drafting. Build host,
load average 26 to 31 on 16 cores, no model key, only 127.0.0.1 reached. Exit 0 = the finding is still there.

| Script | Output on 0.1.27 | Exit | Wall time |
|---|---|---:|---:|
| `shared-runtime-turns-run-one-at-a-time` | 4 threads, 16 requests each: no tools = at most 4 in flight, 7.7 s; one decorated tool = at most 1 in flight, 15.0 s; all 8 turns `completed` | 0 | 55.5 s |
| `concurrent-first-turns-race-on-migrations` | 3 rounds × 4 threads. One runtime, first turns at once: 7 of 12 `completed`, 3 `UNIQUE constraint failed: migrations.version`, 2 `duplicate column name`. Four runtimes built at once on one file: 3 of 12 `completed`, 7 `MigrationError` (`duplicate column name` or `table … already exists`), 2 `UNIQUE constraint failed: migrations.version`. Both controls (warm-up turn; runtimes built one after another): 12 of 12 `completed` | 0 | 128.3 s |

Duplicate search the same day (`gh search issues --repo openminion/openminion --include-prs`, read-only, 10 phrases
such as `tool-registry lock`, `migrations.version`, `sqlite migration race`): 0 open issues on either topic. The
closed shared-runtime handoff issue (#371) is referenced, not repeated; one merged pull request on competing schema
starts is named in the migration question. The race counts vary between runs because they depend on timing.

## Independent check of the frozen result

Is each row of the frozen result that asks someone to act right? `scripts/check_results.py` (ADR 0033) reads the
frozen result file `docs/results/openminion-2026-12-17.json` (`as_of` 2026-12-17 18:33:35 UTC) and, for each of its
50 rows with FOLLOW_UP_DUE, TAKEOVER_ALLOWED or MAINTAINER_REPLY_PENDING, the GitHub record of the thread and of the
pull requests the row links: opened, comments, submitted reviews, inline review comments, commits. Events after `as_of`
and `[bot]` accounts are dropped. A row matches when the last event is by the side the action names (a maintainer for a
follow-up or takeover, a contributor for a reply owed by a maintainer), falls on the row's date (UTC), and is at least
the policy window old (7, 3 and 7 days).

Run on 2026-12-18 13:00 UTC with the script of the commit that adds this section, follow-through 1.1.0, openminion 0.1.27:

```sh
GITHUB_TOKEN=... uv run python scripts/check_results.py
```

| Action | Rows | Match | Disagree | Thread deleted |
|---|---:|---:|---:|---:|
| FOLLOW_UP_DUE | 19 | 19 | 0 | 0 |
| TAKEOVER_ALLOWED | 1 | 1 | 0 | 0 |
| MAINTAINER_REPLY_PENDING | 30 | 28 | 0 | 2 |
| **All** | **50** | **48** | **0** | **2** |

206 requests, all `GET`, 0 others, 172.8 s, no model. #1074 and #1075 answer HTTP 404 on 18 December, both on the REST
API and on the web page: they were deleted after the result froze, so the script cannot read them and counts them as
deleted, not as matches. The frozen result is not changed. The script prints numbers, roles and dates only; its
per-row file goes to `out/`, which git ignores. The cases it decides (match, changed last actor, `[bot]` dropped, event
after `as_of` dropped, window not reached, deleted thread) are tests in `tests/test_check_results.py`, on made-up
records in `fixtures/check-results-2026-12-17.json`.

## #1223 script on a busy machine (2026-12-18)

`repro/concurrent-first-turns-race-on-migrations/under_load.py --runs 10 --burners 16` on openminion 0.1.27,
Python 3.12, a fresh 8-CPU Linux machine with 16 busy-loop processes running the whole time. No key, only 127.0.0.1.

Before the change, the script failed in two ways on busy machines. On the same 8-CPU setup, run 2 ended with
signal 11 (a segmentation fault) inside the "several runtimes built at once" case, so neither control after it reported;
run 3 stopped making progress in the same case and was stopped by hand after more than 9 minutes. On a 2-CPU
machine with 16 busy-loop processes, the 4 runs that finished in the hour took 462 to 749 s each and exited 0.

The change: the case 2 control holds one lock from the build to the end of the first turn, each round runs in its
own child process with its own temporary folder, and a round still running after 900 s is stopped and counted
as a failure. `tests/test_repro_migration_control.py` checks the control never overlaps two start-ups.

| Run | Exit | Wall time | First turns at once | Warm-up control | Runtimes built at once | Built one after another (control) |
|---:|---:|---:|---|---|---|---|
| 1 | 0 | 116.2 s | 11 of 12 | 12 of 12 | 1 of 12, 1 round crashed | 12 of 12 |
| 2 | 0 | 111.6 s | 11 of 12 | 12 of 12 | 0 of 12, 1 round crashed | 12 of 12 |
| 3 | 0 | 123.5 s | 9 of 12 | 12 of 12 | 1 of 12, 1 round crashed | 12 of 12 |
| 4 | 0 | 118.5 s | 10 of 12 | 12 of 12 | 0 of 12 | 12 of 12 |
| 5 | 0 | 111.7 s | 10 of 12 | 12 of 12 | 0 of 12, 1 round crashed | 12 of 12 |
| 6 | 0 | 108.9 s | 10 of 12 | 12 of 12 | 0 of 12, 1 round crashed | 12 of 12 |
| 7 | 0 | 99.8 s | 7 of 12 | 12 of 12 | 2 of 12 | 12 of 12 |
| 8 | 0 | 1002.3 s | 12 of 12 | 12 of 12 | 1 of 12, 1 round stopped at 900 s | 12 of 12 |
| 9 | 0 | 107.7 s | 11 of 12 | 12 of 12 | 1 of 12 | 12 of 12 |
| 10 | 0 | 95.7 s | 12 of 12 | 12 of 12 | 1 of 12, 1 round crashed | 12 of 12 |

Cells count `completed` turns. 10 of 10 runs exited 0: both controls completed every turn in every run, and
at least one raced case failed in every run. The "built at once" case failed in all 10; first turns at once on
one runtime failed in 8. 6 runs had a round crash the interpreter with signal 11. The errors are the ones in the
script's README (`UNIQUE constraint failed: migrations.version`, `duplicate column name`, `table ... already
exists`, and `database is locked` inside a module's Alembic upgrade).

## Check one thread in the browser (ADR 0034)

Does the in-browser check give the labels reader's answer, and does the page load nothing from outside before the
button is pressed? The site was built from the commit that adds this section (follow-through 1.1.0, Pyodide 314.0.8)
and served on localhost; `scripts/check_thread_page.py` pressed it in WebKit as an iPhone 13 on 2026-12-18 14:50 UTC,
English in the light scheme and Malay in the dark scheme, with live jsDelivr and GitHub (no token):

```sh
python3 scripts/check_thread_page.py OUT_DIR http://127.0.0.1:8791/ 1223 1271
```

| Thread | Kind | Answer (labels mode) | GitHub requests | Seconds, en / ms |
|---|---|---|---:|---:|
| #1223 | issue | No action: still inside the agreed window (who waits: the maintainers' status label) | 3 | 35.8 / 35.0 |
| #1271 | pull request | No action: draft pull request; the author has not asked for a review yet | 4 | 2.3 / 2.0 |

Requests that left the site before the button was pressed: 0 in both languages. The first press includes loading
Pyodide and pydantic on a busy host; the second reuses them. A missing thread (#999999) used 2 requests and showed the
"no issue or pull request" message; text that is not a number showed the "type a thread number" message without a
request. Page width 390 of 390 px on the iPhone 13 and 320 of 320 px at 320 px. The same two numbers through
`followthrough.check.check` in CPython on the host gave the same action and line. `scripts/check_page.py` passed both
pages (28 of 28 checks: Chromium and WebKit, 320 px, desktop and iPhone 13, light and dark; lowest contrast 7.47:1).
The decision cases, the error codes and the "only the Accept header" rule are tests in `tests/test_check.py` on a fake
`XMLHttpRequest`; `tests/test_build_check.py` checks that the copied files hash the same as the repository files.

## Follow-up due audit (2026-12-16)

**Correction, 17 December 2026:** the first run below read the issues only and confirmed 23 of 29. That was wrong. The
audit now reads the pull requests linked to each issue through the same module as the sweep (`pr_activity`, ADR 0026),
and on the same digest it confirms 8, of which 7 are right. The first run's table is kept below as it was.

### Second run, issue and linked pull requests (2026-12-17)

Same digest (live read-only sweep of `openminion/openminion`, 2026-12-16 06:22 UTC), same 29 items, events after the
digest's time ignored. Run on 2026-12-17 with the audit script of the commit that adds this section, openminion 0.1.27. Linked = cross-referenced in
the issue timeline, or an open pull request in the sweep's snapshot that names the issue.

```sh
uv run python scripts/follow_up_audit.py out/<date>/digest.json --snapshot state/snapshots/<repo>/<stamp>.json \
  --detail out/audit-<date>.json
```

| Verdict | All | Decided by a label | Decided by a model reading |
|---|---:|---:|---:|
| `due`: a maintainer acted last, on the issue or in an open pull request, at least 7 full days before | 8 | 8 | 0 |
| `replied_in_pr`: the contributor answered in a linked pull request after the last request | 14 | 14 | 0 |
| `early`: a maintainer acted last less than 7 full days before | 7 | 6 | 1 |
| `replied`: the contributor answered on the issue | 0 | 0 | 0 |
| `merged`: a linked pull request merged after the request, none open | 0 | 0 | 0 |
| `no_request`: no maintainer comment or review anywhere | 0 | 0 | 0 |
| `error`: GitHub did not answer | 0 | 0 | 0 |
| **Audited** | **29** | **28** | **1** |

**8 of 29 confirmed; 7 were right.** Reading the pull requests changed 20 of the 29 verdicts against the issue-only
reading. The audit made 147 requests, all `GET`, and cost no model money.

- The 14 `replied_in_pr` threads: the contributor had pushed commits, commented or answered a review in a linked pull
  request after the maintainer's last word on the issue. #926 is one: a maintainer asked for a pull request on
  3 December and the contributor opened #977.
- 5 of the 7 `early` threads were `due` on the issue alone: a maintainer had acted in the linked pull request within the
  last 7 days.
- One of the 8 `due` threads, #567, is not a real follow-up: the maintainer's last message on its pull request accepts the
  work for later. A timeline cannot show that; only reading the message can, and the rule does not do that yet.
- The 29 threads, with the answers checked by hand, are a test case in `tests/test_follow_up_audit.py`, built from
  `fixtures/follow-up-2026-12-16.json` (numbers, roles and times only).

### First run, issue only (2026-12-16)

Were the "follow-up due" items of a live digest right? `scripts/follow_up_audit.py` (ADR 0025) reads each thread's GitHub
timeline and checks it without a model. Digest: the live read-only sweep of `openminion/openminion` on 2026-12-16, 06:22 UTC.
Audit run the same day, commit 7e357b4; events after the digest's own time are ignored.

```sh
uv run python scripts/follow_up_audit.py out/<date>/digest.json --detail out/audit-<date>.json
```

| Verdict | All | Decided by a label | Decided by a model reading |
|---|---:|---:|---:|
| `due`: a maintainer had the last word, at least 7 full days before the sweep | 23 | 22 | 1 |
| `early`: a maintainer had the last word, less than 7 full days before | 2 | 2 | 0 |
| `replied`: the contributor had already answered | 0 | 0 | 0 |
| `no_request`: no maintainer comment or review to someone else | 4 | 4 | 0 |
| `error`: GitHub did not answer | 0 | 0 | 0 |
| **Audited** | **29** | **28** | **1** |

**23 of 29 (0.793) were confirmed.** All 29 follow-up items of the digest were audited. In all 23 the last maintainer
post is on the day the digest names. The audit made 59 requests, all `GET`, and cost no model money.

The six that were not confirmed:

- The 4 `no_request` threads were opened by a maintainer and carry the label `status:contributor-in-progress`. The digest took the
  maintainer's own opening post or later comment as the request. Nobody else was asked in a comment, so a follow-up has no clear addressee.
- The 2 `early` threads were 6 days 21 hours and 6 days 16 hours old. The digest counts calendar days; the audit counts
  full 24-hour days.

What this does not show:

- 28 of the 29 items came from a status label, so this measures the label-first path (ADR 0019). One item says nothing about
  the model's readings; for those see the label agreement.
- The audit sees who wrote last and when. It does not judge whether the maintainer's comment asked for anything.
- A pull request opened in answer to an issue is not counted as a reply. Some of these issues have one, so a person should
  look before following up.
- It checks the items that were reported. It does not look for follow-ups the digest missed.
