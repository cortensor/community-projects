# 0034. Check one thread in the browser with the same Python files

Date: 2026-12-18 · Status: accepted

## Context

A judge who wants to see the rules work on a thread of their own choosing had two ways in: the daily sweep page
(every open thread, read by the scheduled workflow) or a local install with a GitHub token. Neither answers
"what does Follow-Through say about #N right now?" in a browser, without an install or a key.

## Decision

The demo site gets a page per language (`[check] paths` in `config/pages.toml`) with one field and one button.
Nothing outside the site loads until the button is pressed. Then the page loads Pyodide at a fixed version from
jsDelivr (`[check] pyodide_url`, MPL-2.0), writes the repository's own files into its file system, and calls
`followthrough.check.run`. The files are listed in `[check] files` and copied byte for byte by
`scripts/build_check.py`; `tests/test_build_check.py` compares their hashes with the repository files.

`followthrough.check` is the labels reader (ADR 0028) for one thread: it reads the thread by number with the same
`GitHub` client (`GitHub.one_thread`, so no list of every open thread is fetched), then runs `decide.decide_all`,
`decide.with_pr_activity` and `digest.build`, which are the functions `followthrough sweep --reader labels` runs.
The answer is the digest item and its line in the page's language, plus the thread kind, status labels and who is
waited on, worded as on the results page.

To run in Pyodide, `decide_all` and `with_pr_activity` moved from `sweep.py` to a new `decide.py` (re-exported by
`sweep`), and `digest.py` imports `ReadOutcome` for type hints only, so no file the page loads imports the
OpenMinion SDK. `GitHub.each` reads one item after another when `parallel_reads` is 1, because a browser cannot
start threads; the page sets that, and no rate-limit wait, through `[check.github]`.

In the browser a synchronous `XMLHttpRequest` replaces `urllib.request.urlopen` (`check.xhr_opener`). It sends
only the `Accept` header, so there is no preflight request and never a token. GitHub allows 60 requests an hour per
address without a token; one check made 2 to 4 requests in the measured runs. The page shows the requests used and
the limit GitHub reports, and a used-up limit, a missing thread or no connection is a message with a link to the
frozen result, not a stack trace.

## Consequences

- A thread is read on its own. A full sweep also sees the other open threads, so an issue that an open pull
  request only mentions can get a different line in a sweep; the page says so.
- The first press downloads Pyodide and pydantic (a few megabytes); later presses in the same visit reuse them.
- Rollback: drop `[check]` from `config/pages.toml`, the `build_check` call in `scripts/build_pages.py`,
  `check.js` from `[landing] copy`, and the links to the page. `decide.py` and `GitHub.one_thread` can stay.
