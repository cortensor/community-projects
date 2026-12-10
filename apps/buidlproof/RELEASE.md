# Release history — BuidlProof

## v0.1.0 — 29 Nov 2026

Initial release, built for Cortensor Hackathon #5.

- Claim extraction from README files (tests, feature, link, licence, setup).
- Deterministic checkers for every category, exposed both as plain functions
  and as OpenMinion tools (read-only, idempotent).
- OpenMinion orchestrator with per-category `subagent()` children and
  `Handoff` peer agents; provider selection between OpenRouter (tool loop),
  Cortensor Portal (no-tool summary turn), and deterministic-only mode.
- Session memory with audit-to-audit delta reporting.
- Permission gate: read-only by default, writes require human approval.
- Typed Pydantic Proof Report rendered to Markdown.
- 26 pytest tests; example Proof Reports for BriefMinion, a self-audit, and a
  fixture delta proof.
- Demo video (1m 40s) showing real audits and the delta proof.

### Post-submission updates

- 30 Nov 2026: links category re-run live, one URL per turn (3/5 verified
  through the LLM tool loop, all PASS; 5/5 PASS deterministically).
- 5 Dec 2026: raw live-run evidence (JSON) published under `examples/` in the
  standalone repository; BUIDL logo added on DoraHacks.
- 10 Dec 2026: README and findings doc corrected to point at the published
  evidence files.
