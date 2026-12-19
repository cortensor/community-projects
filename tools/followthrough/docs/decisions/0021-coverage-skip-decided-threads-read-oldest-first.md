# 0021. Coverage: no model turn for threads the rules already decide, oldest threads first, a coverage share

Date: 2026-12-16 · Status: accepted

Builds on: 0010 (one runtime per worker, reading cache, `metrics.json`) and 0019 (label first). Nothing in them is
replaced; this decision changes which threads reach the model, in what order, and what `metrics.json` reports.

## Context

What ADR 0010 already does, and still does:

- One OpenMinion runtime and one home per reader worker, `max_concurrency = 4`, a 240 s turn timeout.
- A reading cache: a thread goes to the model only when it changed since its last reading that passed the guard.
- A time limit next to the money limit: no reader turn starts after minute 16.

What was still wrong, measured on the first daily sweep of `openminion/openminion` (2026-12-16, 403 open threads,
`docs/TEST-RESULTS.md`, Daily sweeps): 34 threads (8.4 %) had a valid reading and 347 were not reached when the time
limit stopped the sweep. Every thread without a cached reading went to the model, including:

- threads the rules decide without any reading: `status:awaiting-release` with a merged pull request in the latest
  release is `READY_TO_VERIFY` from the snapshot alone (68 in that snapshot, 5 of them in the digest, because the
  rule ran only after a thread was read);
- threads with one mapped status label, which ADR 0019 decides from the label first (271 of the 403).

Threads went to the model in snapshot order (newest created first, the GitHub API default), so a sweep stopped by the time limit
left out the threads nobody had touched for longest, which are the ones whose seven-day window runs out.

## Decision

- **(a) No model turn for what the rules decide alone.** `[sweep] skip_model = ["release", "label"]` in
  `config/policy.toml`. "release" = the ready-to-verify rule holds; "label" = exactly one mapped status label with
  `label_first` on. Such a thread is not sent to the model; its outcome is marked `release` or `label`. A cached
  reading is still used for it when there is one (it costs nothing and carries the quoted dates).
  Exception: `[sweep] read_before = ["FOLLOW_UP_DUE"]`. A labelled thread for which the label alone would give a
  follow-up goes to the model after all, because only a reading finds a date the contributor promised.
  `decide_all` now also applies the ready-to-verify rule to a thread that was not read and has no label.
- **(b) Oldest first.** `[sweep] read_order = "least_recently_updated"`: the threads that go to the model are
  sorted by `updated_at`, oldest first. The digest keeps snapshot order.
- **(c) Workers.** `max_concurrency` stays 4, measured against 6 and 8 (below): no timeouts with 4. The profile settings are in
  `[profile]` of `config/ops.toml`.
- **(d) Coverage share.** `metrics.json` gets `coverage`: open threads, covered, share, and every part by name:
  new readings, cached readings, decided by label, decided by release (covered), guard rejected, read failed,
  not reached (not covered). Each thread counts once. A reading the guard rejected covers nothing unless a label or
  the release rule decided the thread. "Complete coverage" may only be written when the share is 1.0.
- `followthrough agree` does not use any of this; it calls the reader directly and stays blind to labels.

## The turn profile (c)

`scripts/turn_profile.py` runs the real reader code on the synthetic fixture with every model answer replayed from
`fixtures/recorded/`, so it needs no key and spends nothing. The replay server holds each answer back for
`[profile] latency_ms` to stand in for the provider. Results: `docs/TEST-RESULTS.md`, Coverage and reader turns.

Measured on 2026-12-16 (openminion 0.1.27, 4.5 s per replayed answer, 20 turns per run):

- One turn alone: 41.1 s, of which 37.8 s waiting for the model, 1.4 s of CPU, 8.4 model calls and 2.8 tool calls.
- One run per setting first: 2.64, 2.46 and 2.71 readings per minute with 4, 6 and 8 workers. Then three interleaved
  runs per setting: medians 2.85, 2.68 and 3.15, ranges 2.62 to 2.86, 2.47 to 2.84 and 2.68 to 3.45. The ranges
  overlap; three runs do not show whether 8 workers read more than 4.
- Failed turns (240 s timeout) over the three runs: 0 of 60 with 4 workers, 8 of 60 with 6, 12 of 60 with 8. A failed
  live turn is booked at the USD 0.02 reserve and leaves the thread unread.
- `max_concurrency` stays 4 because it had no timeouts, not because more workers are shown to add nothing. Coverage
  comes mainly from (a), (b) and the cache.

## Consequences

- At most 159 of the 403 threads in the 2026-12-16 snapshot still need a model turn: 132 without one mapped label
  and 27 labelled threads that would otherwise get a follow-up. Fewer as the cache fills. This is a count from the snapshot, not a measured sweep; the next daily
  sweep measures it.
- A thread decided by its label alone has no quoted follow-up, so it can be `FOLLOW_UP_DUE` but never
  `TAKEOVER_ALLOWED`; its dates come from post times in the snapshot (the newest post from the side that asked).
  When the thread already has a cached reading, that reading is used as before.
- **A label alone can be wrong in both directions about a promised date.** Example: a maintainer asks on 1 November,
  the contributor promises 25 November, the maintainer says thanks on 3 November. The label alone gives a follow-up
  from 10 November; the reading gives none until the promised date has passed. `read_before` sends such a thread to
  the model (`tests/test_coverage.py`). Two limits remain:
  - Too early: when that reading fails, is rejected by the guard, or is not reached before the sweep stops, the
    label still decides (ADR 0019) and the follow-up may come before a promised date. The digest line says that the
    label decided, and nothing is posted without a person's approval.
  - Too late: when no maintainer wrote after the contributor's last post, the label alone gives no action and the
    thread is not read, so a promised date that passes is not noticed. 39 threads labelled as waiting on the
    contributor were in this state in that snapshot; how many hold a promise is not known. `skip_model = ["release"]`
    reads them all, at the cost of more model turns.
- When a sweep stops early, the newest threads wait for the next run instead of the oldest.

## Rollback

`skip_model = []` sends every changed thread to the model again; `read_order = "snapshot"` restores the old order.
`metrics.json` keeps `coverage` either way; nothing else reads it. Or `git revert` the commit.
