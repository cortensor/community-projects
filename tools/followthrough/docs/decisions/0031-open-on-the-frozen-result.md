# 0031. The README, the landing hero and the video poster open on the frozen result

Date: 2026-12-17 · Status: accepted

## Context

The first screen a reader saw was a synthetic sample: the README's first image and the landing hero showed the fixture
digest of a made-up repository with 6 threads, and the first README sentence quoted a request count from an older
sweep. The real result of a live sweep of openminion/openminion (ADR 0030) sat several links away.

## Decision

- The sentence under the README's first link row states the frozen result: its UTC day, open threads, follow-ups due,
  threads waiting for a maintainer, threads ready to verify, and the request count with 0 writes, linked to the result
  page. `tests/test_readme_result.py` reads each number from the result file, so a new frozen result fails the test
  until the sentence is updated.
- The first README image is the result page (`[[shots.readme]]` entries with `page = "results"`), linked to it.
  The fixture digest screenshots stay further down, labelled as the sample for a synthetic repository.
- The landing hero's main button and browser bar point at the result page, and its device frames photograph it
  (`[shots] page = "results"` in `config/pages.toml`).
- `scripts/poster.py` photographs the English result page of a built site instead of a sweep's own `digest.html`,
  and refuses a result file that is not from a live sweep or whose start time is not `video_poster_run`. This replaces
  the poster source named in ADR 0023; the rest of ADR 0023 stands.
- The older baseline figures (34 of 403 valid readings, 13 of 36 rejected) leave the READMEs and the landing text and
  stay, dated, in `docs/TEST-RESULTS.md` and `RELEASE.md`.

## Consequences

- Every image a reader sees first carries real thread numbers, labels, dates and counts, and no titles, names or quotes
  (ADR 0030 keeps those out of the data).
- Rolling back: set `[shots] page = "digest"`, drop the two `page = "results"` README shots, point the hero button back
  at `{{@digest}}`, and run `scripts/shots.py` again.
