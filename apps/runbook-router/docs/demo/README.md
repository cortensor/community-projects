# Demo assets

| File | What it is |
|---|---|
| `runbook-router-demo.mp4` | The delivered demo: 88 s, 1920×1080, H.264 + AAC, English narration, burned-in captions |
| `captions.srt` | The same captions as a sidecar file (English) |
| `manifest.json` | Capture times, command durations and the run-record ids behind the screens |

The video is a replay of captured stdout from one real run of this build on 2026-12-18: one
checkout, one OpenMinion home, one ledger, so `rb_01_payment_webhook_500` carries the same version
hash in the ingest table, in `ledger`, and in the citation. Nothing on screen is hand-written and no
number is typed by hand. Waits over ~1 s are time-cut and labelled on screen (`53 s (cut)` on the
ingest badge).

The live answer in it is `gemini-3.5-flash-lite` over the OpenAI-compatible endpoint; the fixture
bench is the deterministic backend and is labelled as a pipeline check, not model quality. The API
key used for the live run is not in this repository.

Scene map: 0:00 the problem · 0:13 ingest + ledger · 0:28 live answer + validator · 0:43 refusals ·
0:57 measured results · 1:15 close.

See `docs/DEMO.md` for the cue sheet and the exact commands.
