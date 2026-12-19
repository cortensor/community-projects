# Follow-Through for judges

One page per judging criterion: one line of evidence and one link for each. Every number comes from
[`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md), which also lists every failure.

Start here:

- The result: [one live sweep of openminion/openminion, frozen at 2026-12-17 18:33 UTC](https://aimanmalib.github.io/followthrough/openminion/):
  472 of 472 open threads decided, every thread number linked to its issue or pull request with its status label, dates and action
  ([today's sweep](https://aimanmalib.github.io/followthrough/openminion/latest/) is rebuilt daily).
- Video, 2:34: [the frozen result, one thread traced to its pull request, then the approval gate](https://youtu.be/-dhE8pWmJqM).
- No key, Docker only: `bash demo/run.sh` ([demo guide](demo/README.md)).
- Live on openminion/openminion with a GitHub token and no model key:

  ```sh
  GITHUB_TOKEN=$(gh auth token) uvx --from git+https://github.com/aimanmalib/followthrough followthrough sweep --live --repo openminion/openminion --reader labels
  ```

- The demo page: [aimanmalib.github.io/followthrough](https://aimanmalib.github.io/followthrough/).

## Working functionality and useful outcome

A live sweep of openminion/openminion sends only `GET` requests, every model reading quotes the comment it rests on, and a comment
is posted only after a person approves it: `deny` posted 0 comments, `allow_once` posted exactly 1, byte-identical to
the draft. The 50 rows of the frozen result that ask someone to act were checked against GitHub by a separate script,
[`scripts/check_results.py`](scripts/check_results.py), on 18 December 2026 (UTC): 48 match on who acted last and when,
0 disagree, and 2 threads were deleted after the result froze. Evidence: [Tests and measured results](README.md#tests-and-measured-results).

## Meaningful OpenMinion SDK usage

`subagent()`, typed `@tool` arguments, `output_type`, the dangerous-tool approval callback, cron, `doctor` and the
provider `base_url` each carry a real step of the sweep; each block is listed with the line of code that uses it
and its evidence: [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md).

## Reproducibility and demo quality

`demo/run.sh` replays recorded model answers offline, and public CI runs it, the offline suite and the fixture sweep in
English and Malay on every push to `main`. Evidence: [`demo/README.md`](demo/README.md) and
[`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md).

## Building-block findings and improvement feedback

Six OpenMinion findings are filed upstream: two bugs and two performance questions as #1220 to #1223, each with a
key-free script that talks only to 127.0.0.1; a bug in `skill ingest` when the user id has no passwd entry as #1245;
and the Cortensor Portal finding, fact extraction's timeout never reaching its request, as #1293 (related to #634,
another reporter, a different layer). Fixes are proposed in five upstream pull requests (#1231, #1232, #1246,
#1271, and #1296 for #1293, a draft); none is merged yet; a maintainer asked for changes on the first four (17 and 18 December). Evidence: [Upstream](README.md#upstream), [`repro/`](repro/README.md) and [`LEARNED.md`](LEARNED.md).

## Relevance to Cortensor builder workflows

It was built and measured on the OpenMinion repository itself, for its maintainers, and the SDK's Cortensor Portal
preset was run on the same probes, again on 18 December 2026 with `brain.auto_fact_extraction.enabled = false` (tool
probes still 0 of 9). Evidence: [Cortensor Portal in `LEARNED.md`](LEARNED.md#cortensor-portal).

## What did not work

Label agreement was 0.171, 0.204 and 0.195 against a 0.80 target, and none of the five upstream fix pull requests is
merged yet. Both are measured in [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md) and explained in
[Limits and honest notes](README.md#limits-and-honest-notes).
