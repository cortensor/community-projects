# 0029. A scheduled daily sweep, published at its own address with no commit

Date: 2026-12-17 · Status: accepted

## Context

The product promise is "your follow-up rules, applied every day". The published results so far were runs made by
hand on one machine. A visitor could not see the tool working on its own, every day, on a real repository.

Three limits shape a scheduled run on GitHub Actions:

- The workflow token allows 1,000 REST requests an hour for one repository. A cold sweep of a repository with about
  440 open threads needs close to that number; conditional requests that come back 304 do not count.
- GitHub Pages replaces the whole site on every deployment. A daily job that publishes only its own page would delete
  the landing page and the sample digest, and the push-triggered Pages workflow would delete the daily page in turn.
- A model key in a scheduled public workflow is a cost and a secret to guard. The labels reader (ADR 0028) needs none.

## Decision

- `.github/workflows/sweep.yml` runs once a day (and by hand) a live sweep of the repository named in
  `config/pages.toml` `latest_repo`, with `--reader labels`: GET requests with the workflow's own read token, no
  model key, no draft, no commit and no push. It builds the whole site (landing page, sample digests, daily page) and
  deploys it in the same `pages` concurrency group as `pages.yml`.
- The daily page goes to `latest_paths` (`/openminion/latest/` and `/ms/openminion/latest/`). Both languages are
  rendered from the one sweep's `digest.json` and `metrics.json`, so the second language costs no requests. The page is
  the existing digest page: thread numbers, dates, counts and our own sentences, no text from the threads.
- `sweep.yml` saves that run's `digest.json` and `metrics.json` to the Actions cache; `pages.yml` restores the newest
  one and publishes it again. Without one, `scripts/build_pages.py` writes a page that says no daily sweep is
  published yet, instead of a 404 or an old number presented as new.
- Rate limit: the GitHub client can wait instead of stopping. `github.rate_limit_wait_s` stays 0, so a person at the
  command line is told at once when the limit resets. The workflow sets the variable named in
  `github.rate_limit_wait_env` to 7,200 seconds: the client sleeps until `X-RateLimit-Reset` (or `Retry-After`) plus
  `rate_limit_margin_s`, then asks again, inside a 150-minute job. The ETag cache (`state/cache`) is kept between runs
  through the Actions cache, also when a sweep fails.
- A failed sweep deploys nothing: the site stays as it was and the run shows red.
- The job does nothing while the repository is private (`if: !github.event.repository.private`).

## Consequences

- The site gains two pages; the Pages build now checks for six `index.html` files.
- The dated, frozen result page and its cross-links are separate work; this page states its own date and reader.
- Rolling back: delete `sweep.yml`, drop the third argument from `build_pages.py` in `pages.yml`, and the site
  returns to four pages. The waiting code is inert while the budget is 0.
