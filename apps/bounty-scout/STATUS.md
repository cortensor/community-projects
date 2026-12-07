# Project Status – Bounty Scout

**Maintainer:** @theButcherARC
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)
**Standalone repo:** https://github.com/theButcherARC/bounty-scout
**DoraHacks Build:** https://dorahacks.io/build/50049

---

## ✅ Current State

- Working OpenMinion agent on `openminion==0.1.1`: evaluates a bounty or
  hackathon listing URL and produces a structured fit report (payout,
  deadline, effort estimate, honest 1-5 fit score)
- Bounded subagent delegation with Pydantic typed outputs (`BountyFacts`,
  `FitReport`); invalid model replies raise and are retried
- Persistent session (`session_id="bounty-scout"`) recalls past evaluations
- Demo video (106s) submitted with the DoraHacks Build; a real generated
  report is in `examples/sample-report.md`

## 🔧 Next Steps

- Run against the Cortensor Portal provider once access is available
- Add more listing sources (DoraHacks, Devfolio) as first-class fetchers

## 🐞 Known Issues

- Free-tier hosted endpoints (1 req / 30s) make multi-turn tool loops slow;
  the agent works around this with a deterministic plain-Python page fetch
  and a 35s backoff retry
- The SDK httpx transport fails on IPv6 entries in `no_proxy`; the script
  clears `no_proxy`/`NO_PROXY` itself (details in `WHAT_WE_LEARNED.md`)
