# Project Status: PhishCheck

**Maintainer:** @theguynextd0r
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state
- 19-rule deterministic phishing engine (headers, auth results, lookalike/punycode domains, links, attachments, hidden text, AI-targeted injection)
- OpenMinion analyst agent with 5 READ_ONLY tools, forced first tool, streaming progress
- Recovery chain: fresh-session retry, direct-answer subagent, formatter subagent, then the rules verdict; reviewer subagent for second opinions
- Markdown/JSON reports, triage summary, run log with `run.stats`
- 16 offline tests; real runs on Groq `openai/gpt-oss-120b` (4/4 correct)

## Next steps
- Test on Cortensor Portal / Router (`cortensor-portal` provider)
- IMAP/Outlook folder watcher so reported emails are triaged automatically
- Optional sandboxed link expansion (still never visiting the final page)
- Drop the workarounds as OpenMinion fixes R1/R7/R12/R17

## Known issues
- OpenMinion 0.1.27 intermittently refuses the first tool turn (FINDINGS_LOG R17); handled by retry/fallback
- Gemini free tier was too slow for OpenMinion's 4-call turns (R10)
- Rule lists (brands, phrases) are English-centric; edit `rules/phishing-indicators.json` for your organisation
