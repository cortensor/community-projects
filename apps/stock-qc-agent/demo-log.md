# Stock QC Agent - demo log

Run: 2026-12-18 morning WITA. Model backend: OpenRouter free tier via the
OpenMinion SDK built-in openrouter provider (nvidia/nemotron-3-ultra-550b-a55b:free).
Images: demo-input/ (Winter Sports), read-only; outputs in out/.

Summary: {'PASS': 2, 'REJECT': 2, 'UNPARSED': 1}

Honest notes: the first-choice models that morning (openrouter/free,
GLM-5.3 free, Gemma-4 free) timed out or were upstream-rate-limited;
two turns ended on an SDK task-context flake and the retry then hit the
OpenRouter free-models-per-day quota, so b7-42 has no verdict in this
log. b7-11 was misjudged by the model against invented thresholds.
The runner now retries task-context flakes with a fresh session and
parses header verdicts when the JSON block is missing. A clean re-run
is planned after the next daily quota reset. Full detail:
docs/BUILDING_BLOCKS_TESTED.md.

## b7-01-skier-powder-turn.webp

- Verdict: **PASS** (model nvidia/nemotron-3-ultra-550b-a55b:free, 140.4s)
- Reasons: ['parsed from verdict header; no JSON block']
- Metadata written: True
- Note: PASS with metadata written (49 Adobe / 25 Dreamstime keywords)

## b7-04-ski-goggles-helmet.webp

- Verdict: **REJECT** (model nvidia/nemotron-3-ultra-550b-a55b:free, 142.3s)
- Reasons: ['parsed from FAIL header; no JSON block']
- Metadata written: None
- Note: REJECT: empty-centre 0.703, soft centre

## b7-11-ice-skates-closeup.webp

- Verdict: **REJECT** (model nvidia/nemotron-3-ultra-550b-a55b:free, 138.2s)
- Reasons: ['parsed from FAIL header; no JSON block']
- Metadata written: None
- Note: Model REJECT citing invented thresholds (empty-centre 0.408, contour, 2.5MP) - known misjudgement, see findings; metadata from the 2026-12-07 PASS is in out/

## b7-19-frozen-lake-cracks.webp

- Verdict: **PASS** (model nvidia/nemotron-3-ultra-550b-a55b:free, 117.1s)
- Reasons: ['parsed from verdict header; no JSON block']
- Metadata written: True
- Note: PASS with metadata written

## b7-42-ski-helmet-goggles-flatlay.webp

- Verdict: **UNPARSED** (model nvidia/nemotron-3-ultra-550b-a55b:free, 26.8s)
- Reasons: ['agent reply had no JSON verdict block']
- Metadata written: None
- Note: Turn ended on SDK task-context flake; retry hit free-models-per-day quota. Expected REJECT (empty-centre 0.757, soft centre)
