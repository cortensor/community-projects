# Release Notes: Gauntlet

## v0.1.0 (2026-12-13)
- 36 probes over the 10 OpenMinion building blocks, pinned to `openminion==0.1.26`
- Targets: Cortensor Portal, Groq (gpt-oss-20b, gpt-oss-120b, Qwen), Gemini 3.5 Flash-Lite, Gemma 4 31B, and an offline echo target
- Four-agent triage: investigator, typed classifier, reviewer subagent, approval-gated publisher
- Dashboard (`gauntlet serve`) and a static snapshot at https://openminion-gauntlet.vercel.app
- Free-tier pacing by tokens per minute, `gauntlet run --retry` to finish runs as quota returns
- 43 offline tests and CI on Python 3.11 and 3.12
