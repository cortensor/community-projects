# 0030. A frozen results page where every number links to its thread

Date: 2026-12-17 · Status: accepted

## Context

The README, the video and the judges' guide quote one live sweep of openminion/openminion. Until now those numbers
pointed at a table in `docs/TEST-RESULTS.md`: a reader could not open the threads behind a count and check one. The
daily page (ADR 0029) is rebuilt every day, so its numbers move and cannot be the source of a submitted figure.

## Decision

- One live sweep is frozen as tracked data: `scripts/results_data.py RUN_DIR SNAPSHOT OUT` reads the sweep's
  `digest.json` + `metrics.json` and the GitHub snapshot that sweep read, and writes `docs/results/<repo>-<day>.json`.
  Per digest line it keeps the thread number, issue or pull request, the maintainers' status labels (labels with the
  `[labels] status_prefix`), the action, the reason code, its dates, who is waited on, and the pull requests folded into
  it. Titles, bodies, user names, other labels and quotes are not copied; `results.assert_clean` refuses those keys at
  any depth, at write time and again at build time. The snapshot must hold every listed thread, or the script stops.
- `followthrough.results` renders that data as one page per language at `[results_paths]` (`/openminion/`,
  `/ms/openminion/`): three figures from the run (threads decided, threads where someone should act, model cost with
  the request count), jump links per action, how each thread was decided (the metrics coverage parts), then one row
  per line with the number linked to its thread. Lines with no action are folded in a `<details>` element.
- The daily page now uses the same renderer, from the daily run alone. Without a snapshot it shows no kind and no
  labels rather than guessing, and links issues by the issue path (GitHub forwards it for pull requests). The frozen
  page links to the daily page and back, and both say their date and reader.
- Thread link format, paths, the data file and its link live in `config/pages.toml`; words in `locales/` `[results]`.
  The page keeps the digest's tokens and action colours and takes the site's type and page colours; fonts load from
  the site assets by a relative path, so a copy of the site works on any host.

## Consequences

- The site has eight pages; `pages.yml`, `sweep.yml` and their tests check for eight `index.html` files.
- A phone page with every row open is long (about 63,000 px on an iPhone 13). The full-page DSF 3 screenshot of
  `scripts/check_page.py` cannot hold it, so that script now saves the first screen of such a page
  (`screenshot_cut` in its report); overflow and contrast are still checked on the whole page.
- Rolling back: drop `results_file`/`results_paths` and `write_results` from `scripts/build_pages.py`, restore
  `page.render` in `write_latest`, and set the page counts back to six.
