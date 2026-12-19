# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Release notes: [`RELEASE.md`](RELEASE.md).

## [Unreleased]

## [1.2.0] - 2026-12-19

### Added

- Frozen result page at `/openminion/` (ADR 0030, ADR 0031): every open thread of one live sweep of
  openminion/openminion, each thread number linked to its issue or pull request with its status label, dates, action
  and reason. The READMEs, the landing hero and the video poster open on it.
- A follow-up draft folded under each action row of the frozen result, not posted (ADR 0035).
- Daily labels sweep in GitHub Actions, published at `/openminion/latest/` with no commit (ADR 0029).
- Live sweep with no model key (ADR 0028): the `labels` reader, and a wheel that carries its config, so one `uvx`
  command runs it.
- Linked pull requests decide who acted last on a waiting issue (ADR 0026); open pull requests are decided from their
  own activity, reading only the last maintainer message (ADR 0027).
- "Waiting on" follows each line's action, set in `config/policy.toml` `[waiting_by_action]` (ADR 0032).
- Follow-up audit (ADR 0025): `FOLLOW_UP_DUE` checked against the GitHub timeline of the issue and its pull requests.
- Check one thread in the browser with the same Python files (ADR 0034).
- `JUDGES.md`: one line of evidence and one link per judging criterion.
- `repro/` scripts for the start-up migration race (#1223) and for `skill ingest` when the user id has no passwd
  entry (#1245).
- `repro/fact-extraction-timeout-dropped`: OpenMinion's automatic fact extraction sends its request without its own
  `timeout_seconds` (dropped while the context is built), so on the Cortensor Portal it took 438 s of a 480 s turn.
  Key-free, 0.1.27 and upstream `dev`; filed upstream as #1293 (related to #634).
- Provider matrix: a failed turn now records the HTTP status and the provider's error code, not only the error type.
- Independent check of the frozen result (ADR 0033): `scripts/check_results.py` compares each row that asks someone
  to act with GitHub (who acted last, on which day, how long ago), GET only, and names deleted threads apart from
  matches. `followthrough.github` reads pull request reviews, inline comments and commits, and its errors carry the
  HTTP status.
- Provider matrix in BUILDING_BLOCKS.md (ADR 0024): `scripts/provider_matrix.py` runs each block we rely on
  against `echo`, the `anthropic` adapter on a scripted local endpoint, and (with `--live`) the real API, three
  runs per probe. Results in `docs/provider-matrix.json`; a test checks the table matches them.
- Demo video player on the landing page (ADR 0022): a local poster until the visitor presses play, then the
  privacy-mode embed. Set by `video_url` and `video_seconds` in `config/pages.toml`; the page check proves that no
  request goes to the video host before play.
- The player has its own section right after the hero (ADR 0023). Its poster is the digest of the live
  15 December 2026 sweep of openminion/openminion, made by `scripts/poster.py`, with the sweep's start time below it.
- Progress lines on standard error while a sweep reads with the model: how many threads are decided without it, then
  one counts-only line per finished reader turn (valid, rejected by the quote check, failed, USD, elapsed time), and
  after `--draft` what was saved and what the ledger held back. English or Malay. `progress_every` in `config/policy.toml` sets how often; 0 turns them off.

- Demo video cut from recorded real runs, 2 min 34 s, opening on the frozen result (it replaces the 2 min 36 s cut).
  Script and build record: `video/skrip.json`, `video/JANA.json`.

### Changed

- The measured numbers on the landing page now include the 15 December (UTC) sweep (34 of 403 open threads with a valid
  reading; the quote check rejected 13 of 36 fresh readings).

### Fixed

- A digest with unread threads no longer says that all open threads were read: "405 open threads, 120 of them not
  read". The landing page poster is made again from the same sweep with the corrected line.

## [1.1.0] - 2026-12-16

### Changed

- OpenMinion raised from 0.1.23 to 0.1.27 (ADR 0018). The publisher uses the explicit tool request
  `tool post_comment <JSON>`, so the posted text comes from the approved draft and never from the model.
- The key-free demo was recorded again on 0.1.27.
- A sweep no longer sends the model the threads the rules already decide: a fix in the latest release, or one
  mapped status label (`[sweep] skip_model`). A labelled thread that would get a follow-up is still read first, so a
  date the contributor promised is kept (`[sweep] read_before`). The rest go oldest first (`[sweep] read_order`). ADR 0021.
- The reader quotes the maintainer's follow-up post, and the code takes the time from that post. A quote that is not in
  a maintainer post is rejected (ADR 0019).
- A thread with exactly one mapped status label is decided from the label first, marked `source: label` in the digest.
  `followthrough agree` never sees labels and never takes this path (ADR 0019).
- `followthrough agree` allows three runs on the test set (ADR 0020).
- `sweep --draft --out DIR` writes drafts under `DIR`, not under the config folder.

### Added

- `metrics.json` reports a coverage share with every part named (new readings, cache, label, release, rejected,
  failed, not reached). `scripts/turn_profile.py` profiles reader turns on the replayed fixture, no key needed.
- A landing page on GitHub Pages with the fixture digest in phone and browser frames, light and dark screenshots and a
  preview card (ADR 0016, ADR 0017).
- CI can be started by hand, and runs `demo/run.sh` under bash 3.2 against a stand-in `docker`.
- Both READMEs open with a short "Judges in 2 minutes" block.

### Fixed

- A thread that was not read, has no mapped label, and whose fix is in the latest release is ready to verify again;
  before, it was left out of the digest.
- Reader and drafter messages no longer trip OpenMinion's `task_update` check, which ended turns before the reading
  was submitted.

### Measured

- Feature freeze on openminion 0.1.23 (no newer release on 2026-11-21) with final measurements; see `RELEASE.md`
  "Upgrade" and ADR 0015.

## [1.0.0] - 2026-11-18

### Added

- Read-only GitHub snapshots (`GET` only, ETag cache) and a typed thread state with a quote check: every date the
  model relies on must be quoted word for word from a real comment.
- Reader subagents on the OpenMinion SDK, one per changed thread, with spend limits per sweep and in total.
- Deterministic follow-up rules from `config/policy.toml`: follow-up due, take-over allowed, maintainer reply pending,
  ready to verify, no action.
- `followthrough sweep`: digest in Markdown, JSON and a self-contained HTML page, in English or Malay.
- Drafts of up to 120 words, and `followthrough post`, the only write path: stop file, allow-list, then human approval.
- A reminder ledger that holds back a second draft until a thread changes.
- `followthrough doctor`, per-turn telemetry, and `followthrough schedule` (an OpenMinion cron proof with no daemon left).
- `followthrough agree`: agreement between the reader and a repository's status labels.
- `followthrough replay` and `demo/run.sh`: the whole pipeline replayed from recorded model answers, with no key and
  no network.
- `repro/`: three key-free reproduction scripts for OpenMinion findings; `BUILDING_BLOCKS.md` and `LEARNED.md`.
- Community files, README in English and Malay, logo.
- `demo/README.md`: a guide from sweep to digest to draft to approval.

[Unreleased]: https://github.com/aimanmalib/followthrough/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/aimanmalib/followthrough/releases/tag/v1.2.0
[1.1.0]: https://github.com/aimanmalib/followthrough/releases/tag/v1.1.0
[1.0.0]: https://github.com/aimanmalib/followthrough/releases/tag/v1.0.0
