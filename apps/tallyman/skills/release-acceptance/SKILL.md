---
name: release-acceptance
description: Verify a shipped openminion fix on the published package, with the release before it as a negative control.
---

# Purpose

Turn a maintainer's published-acceptance note for one GitHub issue into an executable probe, run it on the
published release that first contains the fix and on the release just before it, and report a verdict a
maintainer can act on without re-running anything.

# Metadata

1. `skill_id`: `tallyman.release_acceptance`
2. `risk_level`: `medium`
3. `channels`: `console`
4. `required_tools`: `tally_read_issue`, `tally_grep_source`, `tally_read_source`, `tally_trial_run`, `tally_submit_probe`
5. `approval_mode`: `auto` for reads; `tally_trial_run` is gated by the application's approval callback

# Inputs

1. `issue` (integer): an issue whose fix pull request is merged.
2. `r_prev`, `r_fix` (versions): resolved by Tallyman from tag containment, never chosen by the model.

# Recipe

1. Read the issue thread and the maintainer's acceptance note (`tally_read_issue`). List every item the note
   asks to verify.
2. Look up exact names in the installed `r_fix` package (`tally_grep_source`, `tally_read_source`). Do not
   guess an API.
3. Write one probe: at least one `bug_specific` check that reproduces the original defect, and one check per
   acceptance item. Items that need PostgreSQL, Kubernetes, another OS or an old SQLite are `env-missing`.
4. `tally_trial_run` the probe. It runs on `r_prev` and `r_fix` in fresh environments with no credentials.
5. Correct probe mistakes only. Never weaken a check because the published fix fails it; that failure is
   the finding.
6. `tally_submit_probe` with the final script and a two-sentence summary.

# Verdicts

1. `ACCEPTED`: every runnable check passes on `r_fix` and a bug-specific check fails on `r_prev`.
2. `REJECTED`: a runnable check fails on the published `r_fix`.
3. `VACUOUS`: nothing fails on `r_prev`; the probe does not detect the defect.
4. `NOT_VERIFIABLE_HERE`: only environment-bound items remain.
5. `NOT_SHIPPED`: a fix commit is in no published release.
6. `PROBE_ERROR`: the probe crashed or timed out on `r_fix`.

# Expected Output

1. A stored probe script, its sha256, both runs' per-check results, and a closure-ready comment.

# Security Notes

1. Probes run with an empty home, no API keys and no tokens; the only network peer is a scripted model
   endpoint on 127.0.0.1.
2. Posting to GitHub is a separate, dangerous tool that a human approves for each post.

# Test Cases

1. #857 (`SQLiteSessionStore(":memory:").close()` leak): the temp-root check fails on 0.1.24, passes on 0.1.25.
2. An issue whose fix landed on `dev` after the latest release: `NOT_SHIPPED`, no probe is authored.
