# Status — BriefBot

- **Status:** active
- **Version:** 0.1.0
- **Owner:** @sadiomonro-boop (Sadio Crypto)
- **Source repository:** https://github.com/sadiomonro-boop/cortensor-briefbot

## Current state

- Working agent on the OpenMinion 0.1 Python SDK (`openminion==0.1.20`)
  with a local Ollama model (`qwen2.5:1.5b`); live run verified
  15 Nov 2026, unit tests 6/6 pass.
- Demo video: 85 s narrated slideshow (`demo/briefbot-demo.mp4`).

## Known issues

- Small-model output quality: the `summary` field can copy page text and
  `risks` can come back empty on a 1.5B model (documented in the README).
- A full run takes ~7 min on a CPU-only VM; timeouts are raised to 600 s.
- Cortensor Portal path not tested (no access).

## Roadmap

- Try a larger model / Portal inference for summary quality.
- Batch mode: brief several bounty URLs in one run and rank them.
