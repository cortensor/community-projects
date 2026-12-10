# Status — BuidlProof

**Status:** Active. Submitted to Cortensor Hackathon #5
(DoraHacks: https://dorahacks.io/build/52350, submitted 29 Nov 2026).

**Current version:** v0.1.0 (`openminion==0.1.22`, pinned to the hackathon brief)

## What works

- Deterministic claim audit (tests, feature, link, licence, setup) against a
  local folder or a GitHub repository, rendered as a typed Pydantic Proof
  Report in Markdown.
- 26/26 pytest tests pass.
- Verified end to end on two real targets: BriefMinion (10/10 claims PASS) and
  BuidlProof itself (21/21 claims PASS), plus a fixture delta proof showing the
  score change between two audits of the same repo.
- Live model-backed runs executed through the real OpenMinion tool loop
  (per-category subagents, OpenRouter free tier): tests 2/2 PASS, setup 3/3
  PASS, links 3/5 verified live (all PASS). Raw outputs are published in the
  standalone repository under `examples/`.

## Known limitations

- Two of five link claims could not be verified through the LLM loop: one was
  refused by the model (grounding refusal, not a dead link) and one was cut off
  by the free-tier daily quota. Both pass on the deterministic engine (HTTP 200).
  No paid credits were added.
- Cortensor Portal was not run live: no Portal API key was ever issued to this
  project, and the hosted Portal route does not expose tool calling, so Portal
  is integrated as a no-tool summary turn only. Participants without Portal
  access are not penalised per the hackathon brief.
- Read-only by design: audits never write into the audited repository, and any
  write action sits behind a human approval gate.

## Roadmap

- Track OpenMinion releases past 0.1.22 and re-run the live per-category audit
  on the current SDK.
- Add more claim categories (demo-video presence, release/tag consistency).
