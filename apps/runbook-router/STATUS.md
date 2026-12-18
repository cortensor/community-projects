# STATUS — runbook-router

| Field | Value |
|---|---|
| Version | 0.1.0 (first implementation) |
| SDK pin | `openminion==0.1.25`, Python ≥ 3.11 |
| State | Local implementation, offline evaluation and a live-model benchmark complete; PR opened: https://github.com/cortensor/community-projects/pull/206 (2026-12-15) |
| Tests | `pytest -q` → 112 passed, offline, ~40 s (7 tests drive the real `openminion` CLI) |
| Offline proof | `runbook-router selftest` → `SELFTEST OK` (dataset + validator + 26-item bench) |
| Bench (fixture) | s3 9/9, s8 21/21, s20 26/26 items; ablations in `bench/results/` |
| Bench (live model) | `gemini-3.5-flash-lite` free tier, `--provider openai`, two passes 2026-12-15: s3 9/9 · s8 20/21 · s20 25/26 and 24/26; cite_hit 28/30 · 27/30; abstain 26/26; **0/56 fabricated quotes** per pass; p50 975–1586 ms |
| Blocking | demo video not recorded (script + transcript ready in `docs/DEMO.md`); DoraHacks build entry; `$COR` wallet + KYC on winning (needs the account holder) |

## Done

- 20 sample runbooks (demo fixtures) with markers, headings and a fixed 26-question set.
- Ingest → `openminion skill ingest/admit/list/show/refresh` → SQLite ledger with drift.
- Router (EN + Korean), bounded capsules, capture proxy, deterministic citation validator.
- Policy refusal layer (secret / permission / out-of-scope), 12/12 refusals, 0/14 false refusals.
- `Agent` backend with `output_type=Answer`, read-only tools and a `dangerous=True` stub writer.
- 112 tests, dataset validator, truncation probe, instruction-cap probe.
- `bench --provider openai` (added 2026-12-15): the same 26 questions against a live
  OpenAI-compatible provider through the capture proxy; two passes archived.

## Next

1. Record the 3:30 demo (script: `docs/DEMO.md`), fill the `{...}` numbers from `bench/results/`.
2. Register the DoraHacks build entry (optional, recommended) once the video URL exists.
3. Answer PR review comments; do not add features before the 2026-12-19 16:59 KST deadline.

## GitHub state (2026-12-15)

- **PR:** https://github.com/cortensor/community-projects/pull/206 —
  `lsm571551:dev-lsm571551` → `cortensor:main`, 97 files, all under
  `apps/runbook-router/`.
- `gh auth status` → `lsm571551` (app installation token); `gh api user` OK. The token
  can push to the fork but cannot create a PR on the upstream repository
  (`Resource not accessible by integration`), so the PR was opened in the browser from
  the user's own signed-in GitHub session.
- The user's fork `lsm571551/community-projects` is writable (`admin, maintain, push`).
- Historical note (2026-12-13): the earlier `gh repo fork` and starring calls failed with
  403 "Resource not accessible by integration"; a fork created from the website is
  pushable. Starring stays a user action (it is a personal account choice).
