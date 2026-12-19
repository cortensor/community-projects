# 0035. Follow-up drafts next to the frozen result

Date: 2026-12-18 · Status: accepted

## Context

The frozen result page (ADR 0030) shows which open threads of `openminion/openminion` need a follow-up, but not
the follow-up itself. A reader had to trust that the drafter, measured only on the synthetic fixture, would write
something usable for a real repository. The frozen result must not change: its counts are quoted in the README,
the video and the judges' guide.

## Decision

`scripts/results_drafts.py` runs the existing drafter (`drafter.py`, the drafter model in `config/models.toml`) once
over the rows of the frozen result whose action is in `config/pages.toml` `results_draft_actions`
(`FOLLOW_UP_DUE`, `TAKEOVER_ALLOWED`). The drafter sees each row's action, reason, computed dates and the
CONTRIBUTING step only, as in a sweep: no thread text, no new GitHub request, no new sweep. A draft that fails the
drafter's checks is tried once more. The drafts go to their own file, `results_drafts_file`:
`{"as_of", "snapshot", "model", "usd", "drafts": [{"number", "action", "text"}]}`. The result file is not touched.

The page builder folds each draft under its row as "Draft follow-up, not posted". Drafts stay in English, the
repository's language; the Malay page says so. `drafts_page.problems` refuses a drafts file whose rows differ from
the result, whose text is empty or holds an `@`, or that carries any other key; the build stops on it.

## Consequences

- A reader sees the exact comment a maintainer would approve for each of the 20 threads, next to the dates it states.
- Model cost of the run is recorded in the file and in `docs/TEST-RESULTS.md`.
- Nothing is posted. Posting stays behind `followthrough approve` and the safety config.
- Roll back: delete the drafts file; the page builds without drafts.
