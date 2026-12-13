# Project Status - Market Brief Agent

**Maintainer:** @Whenruq
**Current Version:** v0.1.0
**Status:** Active

---

## Current State

- Submitted for Cortensor Hackathon #5.
- Answers crypto market questions from live CoinGecko data through three
  read-only OpenMinion tools, with the fetch time cited in every answer.
- Model pinned to the free `meta/muse-ember-1.1:free` on OpenRouter, so a
  run costs $0. Optional CoinGecko Pro/Analyst or Demo keys can be supplied
  through the environment for higher rate limits; no key is required and no
  key is stored in this repository.

## Next Steps

- Add per-coin history windows beyond 24h.
- Optional scheduled briefs.

## Known Issues

- CoinGecko `/simple/price` sometimes omits the 24h change field; the tool
  reports it as unavailable instead of guessing.
