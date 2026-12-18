## Summary

- App: `apps/runbook-router/` (v0.1.0, MIT, openminion==0.1.25)
- What it does: ingests a team's runbooks as OpenMinion skills, answers operations
  questions with a citation (skill id, version, heading, verbatim sentence) that a
  deterministic validator re-reads from the stored runbook, and refuses — naming what
  is missing — when the runbooks do not cover the question or the request is
  destructive, privileged, or asks for a secret.
- Public source: https://github.com/lsm571551/community-projects/tree/dev-lsm571551/apps/runbook-router
- Demo: **88-second screen recording** — [in this branch](https://github.com/lsm571551/community-projects/blob/dev-lsm571551/apps/runbook-router/docs/demo/runbook-router-demo.mp4) ·
  [Google Drive](https://drive.google.com/file/d/1OT7qijDgGjyjI9Ss4ksl2jeMmxNKhVCf/view) (1080p, English narration, burned-in captions; the 3:30 cue
  sheet is in `docs/DEMO.md`). Every terminal line in it is a real run of this build on
  2026-12-18: 20 runbooks ingested, one live `gemini-3.5-flash-lite` answer whose citation
  is re-read from the run record, two policy refusals, the fixture bench and `pytest`.
  Waits over ~1 s are time-cut and labelled on screen; no number in it is typed by hand.
  Scenes: 0:00 the problem · 0:13 ingest + ledger · 0:28 live answer + validator ·
  0:43 refusals · 0:57 measured results · 1:15 close.

## OpenMinion SDK workflow (one turn)

`skill ingest → skill admit → skill list` → router (BM25-lite, EN + Korean) →
bounded skill capsule → `Agent(output_type=Answer, session_id=…)` → deterministic
citation validation → `answered | insufficient_runbook` → run record with `run_id`,
`session_id`, `termination_reason`, captured markers.

The provider `base_url` points at a local capture proxy (`127.0.0.1`,
OpenAI-compatible) so "which runbook reached the model" is measured from the request
body, not asserted. See `docs/SDK_WORKFLOW.md`.

## Building blocks tested

| Block | Surface | Result |
|---|---|---|
| Skills | `skill ingest/admit/list/show/refresh` (isolated `OPENMINION_HOME`) | works; ingest leaves a draft until `admit`; admit is compare-and-swap |
| Agent execution | `Agent(instructions, output_type=Answer, session_id, tools)` | typed output works without skill injection; with skills selected the act loop returns `[act] closure judgment unavailable` (#1021) |
| Model | OpenAI-compatible provider via `base_url`, fixture **and** a live free-tier Gemini model | works both ways; every request recorded and scanned for runbook markers |
| Tools | `@tool(min_scope="READ_ONLY")` ×2 | schemas present in the act entry |
| Permissions | `@tool(dangerous=True)` + `approval_callback` | deny/allow both shown in the demo script |
| Sessions | `session_id`, `run_id`, `thread_id` | recorded per turn |
| Diagnostics | `doctor --json`, run metadata | used by `runbook-router doctor` |
| Memory / Handoff / subagent / plugins | — | **not used** (marked as such, not claimed) |

## Findings (see docs/FINDINGS.md)

1. F1 — agent instructions truncated at 621 chars (duplicate of #811; measured as a
   second data point, with the retrieval-app consequence: the capsule never arrived).
2. F2 — the capsule is the unit of context: `--k 1` drops full coverage of
   multi-runbook questions from 14/14 to 11/14; the selector prompt allows 4 skills
   while the docs describe one.
3. F3 — routing did not degrade 3→20 on our set, but near-duplicate traps are only
   safe because the policy layer refuses; the router alone returns a plausible wrong
   runbook.
4. F4 — `skill list --json` has no content digest or source path (14 fields), so drift
   needs a local ledger; proposal: add `content_sha256` + `source_path`.
5. F5 — skill-selected turns return a narrative instead of the typed answer
   (duplicate of #1021); 4/5 answerable items in s3.
6. F6 — with a live model the residual failure is *sentence selection*, not
   fabrication: 0/112 quoted sentences invalid, but 2–3 answerable items cite a real
   sentence that does not answer the question, and the same prompt at temperature 0
   disagreed between two passes. A citation contract needs a "does the quote answer
   it" check that no deterministic validator can do.

## Results

Deterministic fixture backend (a pipeline check, not model quality — 26 items):

| condition | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | p50 |
|---|---|---|---|---|---|---|---|
| s3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 3 ms |
| s8 | 21 | 11/11 | 11/11 | 0/21 | 10/10 | 0/11 | 6 ms |
| s20 | 26 | 14/14 | 14/14 | 0/26 | 12/12 | 0/14 | 10 ms |

Live model — `gemini-3.5-flash-lite` (free tier) over
`https://generativelanguage.googleapis.com/v1beta/openai`, `--provider openai`,
temperature 0, every request through the capture proxy, 2026-12-15, two passes:

| pass | s3 | s8 | s20 | cite_hit | abstain_ok | fabricated quotes | silent_wrong | p50 |
|---|---|---|---|---|---|---|---|---|
| 1 | 9/9 | 20/21 | 25/26 | 28/30 | 26/26 | 0/56 | 0/56 | 975–1490 ms |
| 2 | 9/9 | 20/21 | 24/26 | 27/30 | 26/26 | 0/56 | 0/56 | 1242–1586 ms |

Both passes are committed (`bench/results/gemini-k2/`, `gemini-k2-run2/`) because they
differ: Q06 fails in both (right runbook, right heading, quotes the numbered steps
instead of the sentence with `backoff with jitter` / `cap 5s`), Q12 fails in one of two
(both citations went to the first runbook). Ablations: `--k 1` (route_hit_all 11/14 at
s20), `--max-chars 800` (cite_hit 10/14), `--no-guard` (abstain_ok 0/12),
`--provider sdk` (cite_hit 1/5, F5). Raw JSON and failure text: `bench/results/`.

## Reproduce

```
pip install -e ".[llm,dev]"
runbook-router validate && runbook-router selftest
runbook-router bench                                   # fixture, offline
export RR_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
export RR_MODEL=gemini-3.5-flash-lite RR_API_KEY=…     # any OpenAI-compatible provider
runbook-router bench --provider openai --conditions s3,s8,s20
pytest -q                                              # 112 tests, offline
```

## Checklist

- [x] public repo + README with setup/run
- [x] 1 working example (20 demo-fixture runbooks, 26 fixed questions, live-model run)
- [x] demo video (1–5 min) — 88 s, [in this branch](https://github.com/lsm571551/community-projects/blob/dev-lsm571551/apps/runbook-router/docs/demo/runbook-router-demo.mp4) · [Google Drive](https://drive.google.com/file/d/1OT7qijDgGjyjI9Ss4ksl2jeMmxNKhVCf/view) (1080p, English narration + captions)
- [x] `docs/BUILDING_BLOCKS_TESTED.md` (unused blocks marked as not used)
- [x] `docs/WHAT_WE_LEARNED.md`
- [x] `docs/FINDINGS.md` with #811 / #1021 cited and a live-model finding (F6)
- [x] MIT license, no secrets, no personal paths (`git archive HEAD` checked; the API
      key used for the live run is not in the repository)
- [x] AI-assisted, reproducible commands, every number regenerable

## Pending (before the 2026-12-19 16:59 KST deadline)

- Demo video: recorded and linked above (88 s, 2026-12-18). `docs/DEMO.md` keeps the
  full cue sheet and the exact commands if a longer cut is ever wanted. No number in
  this PR depends on the video.
- On a winning entry the `$COR` payout wallet and KYC are provided by the account
  holder (`@lsm571551`) in person; nothing wallet-related is stored in this PR.

