# 0020. A third label-agreement test run, declared in advance

Date: 2026-12-16 · Status: accepted

Supersedes: the two-run limit in 0011 (`max_test_runs = 2`). Everything else in 0011 stands: the reader stays blind
to status labels, odd numbers are the dev set and even numbers the test set.

## Context

ADR 0011 allowed the test set to be read twice, so that a number could not be improved by reading it again and
again. Both runs were used in November (0.171 and 0.204 after the guard). ADR 0019 then changed how the follow-up
time is checked and was tuned on the dev set only. Without a third test run there is no held-out number for the
current code, and the only figures for it would come from the set it was tuned on.

## Decision

- `max_test_runs = 3` in `[agreement]` of `config/ops.toml`. The run is still recorded before it starts, so a run
  that breaks on the host or at the provider counts and is reported.
- The third run reads the same 41 test issues as test run 1, from the same snapshot (2026-11-18 02:45 UTC). **This
  set is being read a second time**, after the prompt was tuned on the dev set. Nothing was tuned on test issues,
  but the run is no longer a first look at unseen data, and the report says so.
- The result is published next to test runs 1 and 2, whether it is higher or lower. No earlier number is removed.
- There is no fourth run. Raising the limit again needs a new decision.

## Consequences

- The current code gets one held-out measurement, comparable issue by issue with test run 1.
- The test set is less clean than before. A later change to the reader should be measured on a fresh test set
  (issues labelled after 2026-11-18), not on this one.

## Rollback

Set `max_test_runs = 2`. The third run stays in `state/h2-runs.json` and in `docs/TEST-RESULTS.md`.
