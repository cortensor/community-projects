# 0027. Open pull requests: the code says who acted last, one reading says whether the last message asks for something

Date: 2026-12-17 · Status: accepted

## Context

The sweep of 17 December 2026 (02:43 UTC) left 116 of 431 open threads unread, and 97 of the 119 threads without a
usable reading were pull requests. They were read like issues, with the issue prompt, although who acted last in a pull
request is a fact in its timeline and needs no model. ADR 0026 also left #567 open: a maintainer wrote last in its pull
request, and only the words of that message show that the work was accepted for later.

## Decision

- New module `src/followthrough/open_prs.py`. A live sweep reads the timeline of every open pull request before any
  model runs, and the issue reader no longer sees pull requests (`"pr_activity"` in `[sweep] skip_model`). In order:
  a draft -> NO_ACTION; the newest act inside the window -> NO_ACTION; a contributor acted last ->
  MAINTAINER_REPLY_PENDING; a maintainer acted last and their last comment or review is a change request ->
  FOLLOW_UP_DUE; a maintainer acted last in any other way -> the last message is read.
- New module `src/followthrough/pr_reading.py`. One subagent per such pull request gets that single message through
  `get_last_message` and answers whether it still asks the author for something, with the words that ask. The quote has
  to be in the message, with only line breaks and repeated spaces ignored. When it is not, `submit_verdict` says so
  and the subagent can copy it again in the same turn. Without a quote that is found there is no follow-up. This is a separate
  prompt (`[last_message]`); the issue prompt and the recorded demo do not change.
- A change request that a later maintainer message follows does not decide by itself, because that later message may
  accept the work or put it on hold. On 16 December this was the case for 18 of the 22 pull requests whose newest
  approval or change request was a change request.
- An issue and its open pull request are one line. When the deciding act of an issue is in a pull request, the issue
  takes that pull request's decision; the pull request is then not counted, listed or drafted a second time. The
  links come from the issue's activity (ADR 0026), not from a list.
- Verdicts are cached by message time, prompt and model in `state/`, without any text. A request whose quote was not
  found is not cached, so the next sweep reads it again.
- Comments and timelines are read four threads at a time (`[github] parallel_reads`), still GET only and all in the
  method log. Read one after another, they used up the sweep's time limit before the first model turn.

Everything above is set in `[open_prs]`, `[sweep]` and `[github]` in `config/policy.toml`.

## Result

`fixtures/open-prs-2026-12-16.json` (numbers, roles, kinds, review states, times, draft flags and verdicts) replays the
125 pull requests that were open on 16 December at 06:22:48 UTC. All were also checked by hand.

| Group | Hand check | Code |
|---|---:|---:|
| Contributor acted last, 7 days or more | 13 | the same 13 |
| Last word is a change request, 7 days or more | 4 | the same 4 |
| Maintainer wrote last, 7 days or more: needs a reading | 19 | the same 19 |

The 19 messages were read three times, because the first two runs showed faults:

| Run | Change before the run | Same answer as the hand reading | Requests missed | Requests that are not there |
|---|---|---:|---:|---:|
| 1 | none | 17 of 19 | 0 | 2 (#855, #878) |
| 2 | prompt: accepted or held work is not a request | 15 of 19 | 3 | 1 (#878) |
| 3 | a quote that is not in the message is sent back | 18 of 19 | 0 | 1 (#878) |

The prompt was changed after looking at these same 19 messages, so 18 of 19 is not an independent accuracy figure.
In #878 the message puts the work on hold and also asks for one checklist line at the next update. The hand reading
calls that held; the model calls it a request. The difference is kept and written in the test.

With #567 now NO_ACTION, the issues and pull requests of that day give 17 follow-ups (16 by hand, plus #878), 1 take-over
and 27 waiting on the maintainers.

## Consequences

- A live sweep can finish: see "Open pull requests" in `docs/TEST-RESULTS.md`.
- The draft flag in the fixture was read one day later; #1149 became a draft in between. It is NO_ACTION either way.
- `followthrough agree` is unchanged: it measures the issue reader blind and does not use this module.
- A fixture sweep has no pull request activity, so the demo without a key decides its threads as before.
- Undo: `[open_prs] enabled = false` sends pull requests to the issue reader again.
