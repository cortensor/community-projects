# BriefMinion releases

## Hackathon submission (21 Nov 2026)

- Four-phase research-brief workflow on the OpenMinion 0.1 Python SDK:
  research, digest subagent, structured compose, approval-gated save.
- Live news search (Bing News RSS with Google News fallback) and article
  fetching as agent tools, with per-run tool budgets.
- Deterministic fallbacks for the digest, compose, and save steps, each
  recorded in the run record when used.
- Building Blocks Tested and What We Learned notes from building on the
  SDK.

## Recorded evidence since submission

- Second independent live run on a fresh topic, "AI safety regulation",
  completed 10 Dec 2026 in 501.9 s with zero fallbacks; brief and run
  record kept in the source repository under `docs/examples/`.
- Source grounding enforced in code: sources the run did not retrieve
  are dropped before the brief is saved, and source URLs and timeline
  dates are validated.
- Fetch guard: non-http(s) schemes, localhost, and non-public addresses
  are refused, and article reads are size-capped.
- Hermetic default test run (45+ tests, no model key); live-network
  checks marked and run on request.
