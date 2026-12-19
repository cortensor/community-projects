<p align="center"><img src="brand/logo-512.png" width="112" height="112" alt="Follow-Through"></p>

<h1 align="center">Follow-Through</h1>

<p align="center"><a href="https://github.com/aimanmalib/followthrough/actions/workflows/ci.yml"><img src="https://github.com/aimanmalib/followthrough/actions/workflows/ci.yml/badge.svg" alt="CI"></a> <a href="https://github.com/aimanmalib/followthrough/releases/latest"><img src="https://img.shields.io/github/v/release/aimanmalib/followthrough" alt="Latest release"></a> <a href="https://github.com/aimanmalib/followthrough/blob/main/LICENSE"><img src="https://img.shields.io/github/license/aimanmalib/followthrough" alt="Licence: MIT"></a> <a href="https://pypi.org/project/openminion/0.1.27/"><img src="https://img.shields.io/badge/OpenMinion%20SDK-0.1.27-1c1f26" alt="Built on the OpenMinion SDK 0.1.27"></a></p>

<p align="center"><b>Your CONTRIBUTING follow-up rules, applied every day, with a human approving every comment.</b> · <i>Peraturan susulan CONTRIBUTING anda, dijalankan setiap hari, dengan manusia meluluskan setiap komen.</i><br>
<a href="https://youtu.be/-dhE8pWmJqM">▶︎ demo video, 154 s</a> · <a href="https://aimanmalib.github.io/followthrough/">live demo page</a> · <a href="https://aimanmalib.github.io/followthrough/check/">check one thread in your browser</a> · <a href="#try-it-without-a-key-one-command">one-command demo</a> · <a href="#run-it-on-your-own-repository-two-steps">run on your repo</a> · <a href="#how-follow-through-uses-the-openminion-sdk">how it uses OpenMinion</a> · <a href="#documentation">documentation</a> · <a href="CHANGELOG.md">changelog</a> · <a href="README.ms.md">Bahasa Melayu</a><br>
Built in Malaysia by <a href="https://aimanmalib.com">Aiman Malib</a> · <a href="https://sasateguh.com">Sasa Teguh</a></p>

**17 December 2026 (UTC): 472 open threads in openminion/openminion. 19 need a follow-up, 30 are waiting for a maintainer, 68 can be checked in the latest release.** [See the list](https://aimanmalib.github.io/followthrough/openminion/) · 976 GitHub requests, all `GET`, 0 writes.

## Judges in 2 minutes

- ▶︎ [Demo video, 154 s](https://youtu.be/-dhE8pWmJqM): the frozen result for openminion/openminion, one thread traced to its pull request, then the approval gate on a sandbox repo. Checked: 48 of the result's 50 rows that ask someone to act match the GitHub record on who acted last and when; none disagrees, and 2 threads were deleted after the result froze ([`scripts/check_results.py`](scripts/check_results.py), 18 December 2026 UTC).
- Run it with no key: [`demo/run.sh`](demo/run.sh) needs Docker only and replays 86 recorded model answers offline. [One `uvx` line](#live-with-no-model-key-one-line) sweeps openminion/openminion live with a GitHub token only. Or [check one thread in your browser](https://aimanmalib.github.io/followthrough/check/): the same rule files run through Pyodide and read that thread from GitHub without signing in.
- Six OpenMinion findings filed upstream (#1220 to #1223, #1245, and #1293 from a Cortensor Portal measurement); five have key-free scripts in [`repro/`](repro/README.md). Fixes proposed in #1231, #1232, #1246, #1271 and #1296, none merged yet: [where each one stands](#upstream).
- What did not work: label agreement was 0.171, 0.204 and 0.195 against a 0.80 target. Every number is in [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md); [`JUDGES.md`](JUDGES.md) gives the evidence for each judging criterion.

<p align="center"><a href="https://aimanmalib.github.io/followthrough/openminion/"><img src="docs/images/results-desktop.png" width="660" alt="The result page for openminion/openminion on 17 December 2026 (UTC): 472 open threads, 19 follow-ups due, 30 waiting for a maintainer and 68 ready to verify, each thread number linked to GitHub"></a></p>

Follow-Through applies a repository's own CONTRIBUTING follow-up rules every day: it reads each changed
issue thread and works out who is waiting on whom. It drafts the follow-up a maintainer would write, waits
for a human to approve it, and never sends the same reminder twice.

Busy repositories write these rules down and then track them by hand. The OpenMinion repository opened
188 issues and 318 pull requests in the 31 days to 17 November 2026, and had 107 open items on 18 November.
Its CONTRIBUTING guide says to follow up after 7 calendar days without a reply, and to ask for an update
when an agreed date slips. It allows 3 calendar days after a follow-up before taking work over, and keeps fixed
issues open with `status:awaiting-release` until the fix is checked in a release. Follow-Through turns those
sentences into dated actions, and every date it shows can be traced back to a real comment.
A stale bot closes threads by age; Follow-Through reads each thread to find who is waiting on whom, drafts the
follow-up the guide asks for, and closes nothing.

> **Unofficial.** Not affiliated with, endorsed by, or supported by the OpenMinion or Cortensor teams. It reads
> public GitHub data with GET requests only and posts nowhere except an allow-listed repository, after a human says yes.

Built for **Cortensor Hackathon #5** (November to December 2026) as an agent on the OpenMinion SDK.

[Bahasa Melayu: README.ms.md](README.ms.md)

| Sample digest (synthetic repository), desktop, English | Sample digest, iPhone, Malay, dark |
| --- | --- |
| ![The digest page on desktop in the light scheme](docs/images/digest-desktop.png) | ![The same digest in Malay on an iPhone 13 in the dark scheme](docs/images/digest-phone-ms-dark.png) |

## Features

- **Who is waiting on whom.** One OpenMinion subagent per changed thread returns a typed thread state:
  waiting on the maintainer, the contributor, a release, nobody, or unclear.
- **Quotes that must exist.** Every date the model relies on comes with a quote. The quote must appear word for
  word in one real comment, and the date must be that comment's own time. Otherwise the reading is rejected,
  the thread is marked unclear, and the rejection is counted.
- **Rules, not guesses.** Five actions (follow-up due, take-over allowed, maintainer reply pending, ready to verify,
  no action) come from deterministic rules with a clock you can set (`--now`). Windows, labels, models, prices
  and limits live in `config/*.toml`, not in the code.
- **Drafts a maintainer would write.** Up to 120 words, citing the CONTRIBUTING step, with every computed date in
  the text and no @mentions. A draft that fails these checks is not saved.
- **One write path.** `post_comment` checks a stop file first, then the allow-list, then asks a human
  (`allow_once` or `deny`). No answer means no post. The shipped allow-list holds only the project's own sandbox.
- **No repeated reminders.** A ledger keyed on each thread's state (update time, comment count, labels) holds back a
  second draft until something changes or the entry expires.
- **Spend limits.** USD 1.00 per sweep and USD 20.00 in total (`config/budget.toml`); a sweep that would cross
  either stops with a message.
- **English and Malay.** The command line, the digest and its HTML page take `--lang en|ms`; all strings are in
  `locales/`.

## Try it without a key: one command

To look first, the [demo page](https://aimanmalib.github.io/followthrough/) shows the digest for the synthetic
sample repository ([in Malay](https://aimanmalib.github.io/followthrough/ms/)), rebuilt from `main` on every push.
To run it yourself:

```sh
demo/run.sh
```

Needs Docker only. It builds a small image and runs the real pipeline on the synthetic sample repository: one reader
subagent per thread, the quote check, the rules and the drafter. It prints the digest and the saved drafts.
Every model answer is replayed from `fixtures/recorded/`, recorded once from the real API with
`followthrough replay --record`. The container has no network and no key, and the image is removed afterwards.
A request that was never recorded fails the run with a diff instead of reaching the API. The demo guide
[`demo/README.md`](demo/README.md) walks from sweep to digest to draft to approval, with what to look at in each step.

Without Docker, the same sample runs on saved readings with no model at all:

```sh
uv sync
uv run followthrough sweep --fixture --lang en
uv run followthrough sweep --fixture --lang ms
```

### Live, with no model key: one line

```sh
GITHUB_TOKEN=$(gh auth token) uvx --from git+https://github.com/aimanmalib/followthrough followthrough sweep --live --repo openminion/openminion --reader labels
```

Needs [uv](https://docs.astral.sh/uv/) and a GitHub token (read access to public repositories is enough). The labels
reader reads no message and calls no model: status labels, dates and pull request activity decide what they can, and
the digest says how many threads it left without a decision. A pull request where a maintainer wrote last is not
counted as a follow-up unless that was a change request. Output, caches and the snapshot go to the folder you run it
in; `config/` and `locales/` come with the package. For another repository, copy [`config/`](config/) into that
folder and edit the labels and windows: its rules follow the CONTRIBUTING guide of openminion/openminion
([ADR 0028](docs/decisions/0028-key-free-live-run.md)).

Each sweep also writes `out/<date>/digest.md`, `digest.json`, `metrics.json` and a self-contained `digest.html` (the
page in the screenshots). The run creates `out/`; it is not part of the repository.

## Run it on your own repository: two steps

1. Install and set the keys. Python 3.12 and [uv](https://docs.astral.sh/uv/):

   ```sh
   git clone https://github.com/aimanmalib/followthrough && cd followthrough
   uv sync
   export ANTHROPIC_API_KEY=...            # the model key
   export GITHUB_TOKEN=$(gh auth token)    # read access is enough
   ```

2. Sweep, read the digest, review the drafts:

   ```sh
   uv run followthrough sweep --live --repo owner/name --draft
   uv run followthrough post --repo owner/name --number 42 --draft out/<date>/drafts/42.md
   ```

`post` shows the draft and asks `allow_once` or `deny`; it posts the file's text exactly. It refuses any repository that is not in `config/safety.toml` `allow_post_repos`; add your own repository
there first. Edit `config/policy.toml` for your own follow-up windows and status labels.

Follow-Through does not install a scheduler. `followthrough schedule --daily 06:30 --repo owner/name` proves an
OpenMinion cron task in a throw-away home (one run, then paused and deleted, no daemon left) and prints a line for
your own crontab:

```
30 6 * * * cd /path/to/followthrough && uv run followthrough sweep --live --repo owner/name --draft >> out/cron.log 2>&1
```

`followthrough doctor` checks the OpenMinion setup. Each sweep writes per-turn telemetry
(`out/<date>/telemetry.json`: tokens, cost, run stats; no thread text).

## How Follow-Through uses the OpenMinion SDK

```mermaid
flowchart LR
  G[GitHub REST<br/>GET only, ETag cache] --> S[snapshot]
  S --> R["reader subagents<br/>one per changed issue<br/>@tool get_thread · submit_reading<br/>output_type=ThreadState"]
  R --> Q{quote check}
  Q -- quote not found --> U[unclear, counted]
  Q -- ok --> E[rules from config/policy.toml]
  E --> L{reminder ledger}
  L -- unchanged --> X[no draft]
  L -- new or changed --> D["drafter subagent<br/>@tool submit_draft"]
  D --> O[digest + drafts]
  O --> P["publisher Agent<br/>@tool(dangerous=True) post_comment"]
  P --> H{approval_callback<br/>allow_once / deny}
  H -- allow_once --> W[one POST to an allow-listed repo]
```

- **Agents and subagents.** `src/followthrough/agents.py` builds a reader `Agent` and calls `subagent()` once per
  changed issue, each with its own session and `output_type=ThreadState` (Pydantic). Workers run in parallel,
  one OpenMinion runtime each. Open pull requests skip this reader: the code reads who acted last from the timeline,
  and a second, smaller subagent (`src/followthrough/pr_reading.py`) reads only the maintainer's last message to say
  whether it still asks for something, with a quote that has to be in it. Model profiles (`reader`, `drafter`) are written to `agents.json` from
  `config/models.toml`.
- **Tools.** `get_thread` (`@tool(min_scope="READ_ONLY", idempotent=True)`) reads the saved snapshot, never the
  network. `submit_reading` and `submit_draft` carry the output schema as typed tool arguments.
- **Approval.** `src/followthrough/post.py` defines `post_comment` with `@tool(dangerous=True, min_scope="WRITE_SAFE")`
  and runs the publisher with `approval_callback`. The callback sees the exact body; the tool refuses a body that
  differs from the approved one.
- **Diagnostics, telemetry, scheduling.** `openminion doctor --check-turn --json`, per-turn run stats, and
  `openminion cron create / run / pause` for the schedule proof.
- **Provider endpoint.** The built-in `anthropic` provider's `base_url` points at the local replay server for the
  key-free demo.

What worked, what broke and the evidence for each block: [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md).
Feedback for the OpenMinion team: [`LEARNED.md`](LEARNED.md).

## Upstream

What building on OpenMinion turned up, and where each finding stands. Checked with GitHub search on 17 December 2026 (UTC), #1293 on 18 December:
the table has 6 issues (this project's author filed all 6, #1220 to #1223, #1245 and #1293, all open; the last row is
related to #634, filed by another reporter, at a different layer) and 5 fix pull requests (all open, none merged)
in `openminion/openminion`. On 17 and 18 December a maintainer reviewed the first four and asked for changes; #1296 was opened as a
draft on 18 December. The upstream CI has not run on any of the five yet (workflows from a fork wait for a maintainer to approve them).

| Finding | Reproduction | Issue | Fix pull request | Status |
| --- | --- | --- | --- | --- |
| Bug: a `@tool` parameter typed `datetime` ends the turn before the handler runs | [`tool-datetime-argument`](repro/tool-datetime-argument/README.md) | [#1220](https://github.com/openminion/openminion/issues/1220), open | proposed in [#1231](https://github.com/openminion/openminion/pull/1231); changes requested | still present in 0.1.27; fix under review |
| Bug: `cron run` reports ok without a daemon, and the run never starts | [`cron-run-ok-without-daemon`](repro/cron-run-ok-without-daemon/README.md) | [#1221](https://github.com/openminion/openminion/issues/1221), open | proposed in [#1232](https://github.com/openminion/openminion/pull/1232); changes requested | still present in 0.1.27; fix under review |
| Performance question: agents with decorated tools on one runtime take turns one at a time | [`shared-runtime-turns-run-one-at-a-time`](repro/shared-runtime-turns-run-one-at-a-time/README.md) | [#1222](https://github.com/openminion/openminion/issues/1222), open (related: [#371](https://github.com/openminion/openminion/issues/371), closed) | none planned | still present in 0.1.27; maintainer replied on 17 December |
| Performance question: concurrent first turns on a new SQLite file race on migrations | [`concurrent-first-turns-race-on-migrations`](repro/concurrent-first-turns-race-on-migrations/README.md) | [#1223](https://github.com/openminion/openminion/issues/1223), open | proposed in [#1271](https://github.com/openminion/openminion/pull/1271); changes requested; revised without a lock, draft | still present in 0.1.27; traced on 18 December to three owners; the revision covers two, the third waits for a maintainer decision |
| Bug: `openminion skill ingest` fails with `UNKNOWN` when the user id has no passwd entry (`docker run --user 1000`) | one `docker run` command in the issue; regression tests in the pull request | [#1245](https://github.com/openminion/openminion/issues/1245), open | proposed in [#1246](https://github.com/openminion/openminion/pull/1246); changes requested | still present in 0.1.27; fix under review |
| Measurement (Cortensor Portal): automatic fact extraction's `timeout_seconds` never reaches its request, so a slow provider holds the first request of every turn | [`fact-extraction-timeout-dropped`](repro/fact-extraction-timeout-dropped/README.md) | [#1293](https://github.com/openminion/openminion/issues/1293), open (related: [#634](https://github.com/openminion/openminion/issues/634), filed by another reporter, a different layer) | proposed in [#1296](https://github.com/openminion/openminion/pull/1296); draft, opt-in (applies only when `timeout_seconds` is set) | still present in 0.1.27 and on `dev` (18 December) |

## The problem, in the numbers

Counted with read-only GitHub searches on 18 November 2026 (details in [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md),
"Upstream activity"): 188 issues and 318 pull requests opened in `openminion/openminion` between 18 October and
17 November 2026; 107 open issues and pull requests; 18 open issues labelled `status:awaiting-release`. Each of these
has a CONTRIBUTING rule with a date attached, and nobody is paid to compute those dates.

## What already exists

Stale bots, such as GitHub's own `actions/stale`, count days since the last activity, add a label and close the
thread. They do not know who owes the next answer, they cannot tell a maintainer's promise from a contributor's,
and they act without asking. Follow-Through does not close or label anything. It reads who is waiting on whom,
quotes the comment that proves it, and leaves the decision and the comment to a person.

## Hackathon requirements

| Requirement | Where |
| --- | --- |
| Public source repository and README with setup and run instructions | this README; [Run it on your own repository](#run-it-on-your-own-repository-two-steps) |
| Short explanation of the OpenMinion SDK workflow | [How Follow-Through uses the OpenMinion SDK](#how-follow-through-uses-the-openminion-sdk) |
| One working example | [`demo/run.sh`](demo/run.sh) (no key) and `followthrough sweep --live` |
| Building Blocks Tested note | [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md), 14 blocks |
| What We Learned note | [`LEARNED.md`](LEARNED.md) |
| Bugs with reproduction steps, expected and actual results, safe evidence | [`repro/`](repro/README.md), 5 key-free scripts that talk only to 127.0.0.1 |
| 1 to 5 minute demo video | [2:34 on YouTube](https://youtu.be/-dhE8pWmJqM), a real model-backed run |

## Tests and measured results

All numbers below are copied from [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md), which also lists every failure.

- **Offline suite:** 645 tests passed in CI on 19 December 2026 (UTC), at the v1.2.0 tag, with no key and no network. Public CI also runs the
  fixture sweep in both languages, the key-free Docker demo, and `demo/run.sh` under bash 3.2 (the macOS shell).
- **Approval gate (H4):** in the sandbox demo, `deny` posted nothing, `allow_once` posted exactly 1 comment
  (byte-identical to the saved draft), and a stop file ended the run with exit code 5 before any request.
- **Reminder ledger (H3):** a second sweep with nothing changed makes 0 drafts; one changed thread makes exactly 1.
- **Read-only live sweep (H1) on `openminion/openminion`:** every GitHub request was `GET`, 0 writes; every run
  stayed under USD 1.00. On 17 December 2026 (UTC) the 18:33 sweep decided all 472 open threads in 4.4 minutes with
  976 `GET` requests; the first run that evening decided 470 of 471 (see Limits). Every thread of that sweep, with its
  action and reason, is on the [frozen result page](https://aimanmalib.github.io/followthrough/openminion/).
  On 18 December 2026 (UTC) the drafter wrote the follow-up for its 20 action rows (19 due, 1 takeover) from their
  dates only (USD 0.40 booked: each draft came from the draft tool call, not the final reply, so each turn was
  booked at its reserve); all 20 passed the checks and fold under their rows there, not posted ([ADR 0035](docs/decisions/0035-drafts-next-to-the-frozen-result.md)).
- **Independent check of the frozen result:** `scripts/check_results.py` compared all 50 rows that ask someone to act
  with GitHub on 18 December 2026 (UTC), reading the threads and their linked pull requests with 206 `GET` requests and
  no model. 48 match on who acted last, on which day, and on the age the rule needs; 0 disagree; 2 threads (#1074,
  #1075) were deleted after the result froze and cannot be checked.
- **Quote check (H6):** on fresh live readings in November it rejected 29 of 64 (0.45): 22 of 41 in runs 2 to 4 and
  7 of 23 in the final run. In 28 of the 29 the model gave a follow-up time that matches no maintainer post.
- **Follow-up audit:** all 29 "follow-up due" threads of the 16 December sweep were checked against the linked pull
  requests as well as the issues. 8 still had a maintainer acting last, 7 days or more before; 7 of those were right, and
  in the eighth (#567) the maintainer's last message puts accepted work on hold, which only reading it shows. Reading the
  pull requests changed 20 answers: in 14 the contributor had already acted in a pull request the old rule did not read.
  The rule reads pull requests now, and those 29 threads are a test case ([what I learned](LEARNED.md)). An earlier run of
  the same audit, issue only, confirmed 23; that figure was wrong (correction in `docs/TEST-RESULTS.md`).
- **Label agreement (H2):** 0.171 and 0.204 after the quote check (0.293 and 0.347 as read) in the two November test runs,
  and 0.195 (0.293 as read) in a third run in December on the same 41 issues as the first, read a second time after
  tuning on the dev set only (ADR 0020). Target 0.80.
- **Key-free replay (H5):** 86 recorded model exchanges answered, 0 missed, the digest and 4 drafts written. On a cold CI
  runner, the replay of the earlier 83-exchange recording finished 32 s after the step started.
- **Digest page (R4):** 24 of 24 checks passed in Chromium and WebKit (iPhone 13), at 320 px and desktop width, light and
  dark: no horizontal overflow, no console errors, WCAG AA contrast.

### Tested with

openminion 0.1.27 (pinned), Python 3.12, uv, `claude-haiku-5-5` as the reader and `claude-sonnet-5-5` as the drafter,
Docker for the demo, Playwright Chromium and WebKit for the page checks.

## Limits and honest notes

- **H1 was met on a repeat run, not on the first.** On 17 December 2026 (UTC) the 18:21 sweep decided 470 of 471 open
  threads (the quote check rejected one reading and the thread had no label to fall back on); the planned repeat at
  18:33 decided all 472. 397 of the 472 were decided from labels or pull request activity without a model turn.
  Earlier sweeps decided fewer, 301 of 431 on 17 December at 02:43 and far fewer in the 15 December baseline
  ([daily sweeps](docs/TEST-RESULTS.md)).
- **H2 is not met.** Agreement with the repository's status labels is 0.171, 0.204 and 0.195 after the quote check (three test runs). The largest gap: issues
  labelled `status:maintainer-investigation` whose newest open request is a maintainer's question to the reporter.
- **The quote check rejects about half of fresh live readings.** That is the guard doing its job, but it means many
  threads end up unclear.
- **No upstream fix is merged yet.** Fixes are proposed in five open pull requests (#1231, #1232, #1246, #1271, #1296); on 17 and 18 December a maintainer asked for changes on the first four, and #1296 is a draft ([Upstream](#upstream)).
- **The sweep does not use Cortensor's inference network.** The agent calls Anthropic models through OpenMinion's built-in
  provider. The Cortensor Portal (`oss-20b`, 17 December 2026, three runs each) passed the plain turn 3 of 3 and typed
  output 2 of 3, but no turn that needs a tool call finished: 0 of 9 tool probes and 0 of 3 real pull request
  readings, each at the 480 s limit or a provider error ([Cortensor Portal](LEARNED.md#cortensor-portal)). Run again
  on 18 December with `brain.auto_fact_extraction.enabled = false`: still 0 of 9 tool probes and 0 of 3 readings.
  The Portal held the agent's own tool request about 438 s and answered HTTP 504 `router_timeout`; the readings got
  their first tool call back, then HTTP 502 `model_tool_contract_violation`
  ([with fact extraction off](LEARNED.md#with-automatic-fact-extraction-turned-off)).
- **The sandbox demo uses one account** for every seeded post, and the rules' clock is moved with `--now` instead of
  waiting 8 days.
- **OpenMinion is pinned to 0.1.27.** The SDK releases every few days. The four findings and the demo were measured
  again on 0.1.27; the November live sweeps and label-agreement runs used 0.1.23.

## How the model is used

At run time the agent sends thread text to an Anthropic model through OpenMinion to read who is waiting on whom, and
again to write a draft. The model's answer is never trusted on its own: dates must be backed by quotes that exist in the
thread, the actions come from rules, and a person approves every comment.

## External dependencies

| Dependency | Used for | Terms |
| --- | --- | --- |
| [OpenMinion SDK](https://github.com/openminion/openminion) 0.1.27 | agents, subagents, tools, approval, scheduling | Apache-2.0 |
| Anthropic API, through OpenMinion's built-in `anthropic` provider | reading threads and writing drafts in a live sweep | paid service, your own key; the demo and the tests do not call it |
| GitHub REST API | reading issues and pull requests, `GET` only; one `POST` per comment a person approved, to an allow-listed repository | your own token |
| Docker, with the `python:3.12-slim` and `ghcr.io/astral-sh/uv` images | `demo/run.sh` only | not needed for a live sweep |
| [Hatchling](https://github.com/pypa/hatch) | builds the package (`pyproject.toml`), so `uvx` installs it with `config/` and `locales/` | MIT; build time only |
| 43 Python packages, OpenMinion included | locked in `uv.lock` | each package and its licence: [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md) |
| [Pyodide](https://github.com/pyodide/pyodide) 314.0.8, from jsDelivr, with its pydantic build | the check-one-thread page runs the rule files in the visitor's browser, loaded only after the button is pressed | MPL-2.0 (pydantic: MIT) |
| Figtree and Geist Mono fonts | the demo page, served from this repository | [SIL OFL 1.1](docs/site/fonts/OFL.txt) |

The sample repository in `fixtures/` is synthetic. `config/models.toml` also names two fallback providers; the code never
switches to them, and no result here used them.

## Documentation

| Document | What is in it |
| --- | --- |
| [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md) | every measured number, with the failures |
| [`docs/decisions/`](docs/decisions/) | design decisions, each with a rollback note |
| [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md) | OpenMinion blocks used: where, what worked, what broke, evidence |
| [`LEARNED.md`](LEARNED.md) | feedback for the OpenMinion team |
| [`repro/`](repro/README.md) | key-free reproduction scripts for the findings |
| [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md) | the locked Python packages and their licences |
| [`STATUS.md`](STATUS.md) | what is done and what is not |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | set-up, tests and rules for changes |
| [`demo/README.md`](demo/README.md) | demo guide: sweep, digest, draft, approval |
| [`RELEASE.md`](RELEASE.md) | release notes |
| [`CHANGELOG.md`](CHANGELOG.md) | changes by version |
| [`SECURITY.md`](SECURITY.md) | how to report a vulnerability |

## License

MIT. See [`LICENSE`](LICENSE).
