# 0033. A separate script checks every action row of the frozen result against GitHub

Date: 2026-12-18 · Status: accepted

## Context

The results page and the readme lead with the frozen result of 17 December 2026 (UTC): 50 rows ask someone to act
(follow-up due, takeover allowed, maintainer reply pending). A judge can only trust those rows by opening the threads
one by one. The follow-up audit (ADR 0025) covers FOLLOW_UP_DUE rows of a digest only, and it reads the issue timeline,
not the review, inline comment and commit lists of a pull request.

## Decision

- `scripts/check_results.py` reads the frozen result file and, for every row whose action is listed in
  `config/ops.toml [check_results.actions]`, the GitHub record of the thread and of each pull request the row links:
  opened, comments, submitted reviews, inline review comments, commits. GET only, through `followthrough.github`.
- Events after the file's `as_of` and logins ending in `[bot]` are dropped. Maintainer = its own
  `maintainer_associations` (like the audit, it does not share the setting it checks). A commit takes the association
  its author has elsewhere in the same thread, otherwise contributor.
- A row matches when the last event's role is the action's `last_actor`, its UTC date is the row's date, and its age
  at `as_of` reaches the policy.toml [windows] value for that action. Exit 1 on any mismatch.
- Output names numbers, roles and dates only. The per-row file goes to `out/`, which git ignores.
- A mismatch is read by hand and explained in `docs/TEST-RESULTS.md`; the frozen result is not edited.

## Consequences

- The readmes and `JUDGES.md` can state how many rows match, with the date of the run and the command to repeat it.
- The check reads about six lists per thread, so a run takes a few minutes without a warm ETag cache.
- Undo: `git revert` the commit that added the script; the result file and pages do not depend on it.
