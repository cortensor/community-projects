# 0026. Linked pull requests: who acted last across the issue and its open pull requests

Date: 2026-12-17 · Status: accepted

## Context

The rules (`rules.py`) and the label-first path (`labels.py`, ADR 0019) look only at the posts of the thread itself.
A contributor who answers a maintainer's request by opening a pull request, pushing commits or replying to a review
leaves the issue quiet, so the issue alone said "follow up" while the work was moving. In the sweep of 16 December
2026 (snapshot as of 06:22:48 UTC) 55 threads were put in a waiting action. Each one and its pull requests were then
checked by hand on GitHub: 32 of 54 decisions were wrong (the 55th, #567, is discussed below). The snapshot linked
pull requests only for `status:awaiting-release`, and kept neither who acted in them nor when.

## Decision

- New module `src/followthrough/pr_activity.py`. After the first decision, only threads whose action is in
  `[pr_activity] actions` (FOLLOW_UP_DUE, MAINTAINER_REPLY_PENDING, TAKEOVER_ALLOWED) are read again with their pull
  requests. Nothing changes for the model prompt: the reader never sees this data (planner decision 7).
- Finding the pull requests: open pull requests already in the snapshot whose title, body or comments name the issue
  ("#n" or ".../issues/n", 0 requests), plus the cross-referenced pull requests in the issue timeline, which also
  finds merged and closed ones. The timeline is read for every waiting thread, not only for those the text search
  missed: a thread can have one pull request that names it and another that only links it.
- Each pull request becomes events `{pr, at, maintainer, kind}` with kind opened, comment, review, inline, commit or
  force-push, from one timeline request per pull request. No text and no login is kept. Logins ending in
  `bot_suffix` are ignored. A commit counts for the pull request's author; any login seen with a maintainer
  association in that pull request counts as a maintainer. Events after the sweep's clock are dropped.
- The rule, in order: a pull request merged after the newest issue post with none still open -> NO_ACTION
  (`pr_merged`); an issue a maintainer opened with no contributor post and no pull request -> NO_ACTION
  (`nobody_asked`); otherwise the newest act across the issue and its open pull requests decides: less than the
  window ago -> NO_ACTION (`recent_activity`); a maintainer -> FOLLOW_UP_DUE (kept as it was when that act is on the
  issue and the first decision already asked for a follow-up or a take-over); a contributor ->
  MAINTAINER_REPLY_PENDING. The windows are `[windows] follow_up_days` and `maintainer_reply_days`, measured as
  elapsed time from the act, so an act at 09:24 is not seven days old at 06:22 a week later.
- The digest line names the place ("(in pull request #977)", English and Malay); `digest.json` items carry `pr`.
- `fixtures/follow-up-2026-12-16.json` (built by `scripts/follow_up_fixture.py`, numbers, roles, kinds and times
  only) replays the 55 threads offline. `tests/test_pr_activity.py` checks 54 of them against the hand check.

## Result (fixture, 2026-12-16, openminion 0.1.27)

| Measure | Issue posts only | With pull requests |
|---|---:|---:|
| Wrong of the 54 hand-checked threads | 32 | 0 |
| GitHub requests for the 55 threads | 0 | 131 GET |

#567 stays FOLLOW_UP_DUE: a maintainer reviewed its pull request last, more than seven days before, and only the words
of that review show that the work was accepted for later. Deciding that needs a reading of the last maintainer
message, which is a separate step with its own prompt, not this rule.

## Consequences

- A live sweep makes more GET requests (one issue timeline per waiting thread, one timeline per linked pull request,
  ETag-cached). The fixture sweep and the recorded demo are unchanged: their threads carry no activity.
- `followthrough agree` is unchanged: it measures the reader blind and never uses this module (ADR 0019, 0020).
- Undo: set `[pr_activity] actions = []`, or `git revert` the commit that added this file.
