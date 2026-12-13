# Project Status – Issue Radar

**Maintainer:** @hhddyhiid
**Current Version:** v1.0.0
**Status:** Active

---

## ✅ Current State

- Runs end to end on OpenMinion `0.1.22` (Python 3.12, Linux x86_64) with a real
  model-backed run; tests and probes were re-run on `0.1.24`, `0.1.25` and `0.1.26`
  (most recently 2026-12-13) and the verdicts per release are stored with the results.
- 23 offline tests (`pytest -q`) and 10 deterministic SDK probes in about 10
  seconds; no model or network needed for either. Both are re-run on Python
  3.11 and 3.12 and against the pinned and the latest `0.1.x` release before a
  change is published; the commands are the two in the README, and each probe
  records the release it ran on.
- One recorded free-tier run triaged issue #922 from a public snapshot, wrote the
  report, and a second run added zero decisions (idempotent, no model calls).
- Release-note drafting from merged PRs, a bounded `subagent()` duplicate auditor
  and an approval-gated `propose_label` are wired and covered by the tests.
- Published at https://github.com/hhddyhiid/issue-radar (MIT).

## 🔧 Next Steps

- Add a documented "lean" runtime profile so freshness/judge/reflect calls can be
  turned off for programmatic agents (see `docs/WHAT_WE_LEARNED.md` §8).
- Record a Cortensor Portal / Gemma4 run once access is available; the preset is
  already in `config/agents.cortensor.example.json` and is marked untested.
- If the maintainers want it, send the `task_update` behaviour change in
  `docs/PATCH_PROPOSAL.md` as a fix PR against #719 (never as a new issue — #719 and
  #895 already describe the failure; the hackathon asks for acknowledgment first).
- Batch triage of 8 issues per turn on a larger-context provider (`--limit 8
  --batch-size 5`) to demonstrate the workflow beyond the free tier.

## 🐞 Known Issues

- The free provider caps a request at 16,000 characters, so the demo triages one
  issue per turn. A two-issue batch plus its tool result exceeds the cap.
- Post-turn self-checks (judge/reflect) can hit that cap after decisions are
  already stored; the report states this instead of hiding it.
- `Handoff` is evaluated but not wired: upstream #774 makes the delegated run
  unbounded.
- Portal and Gemma4 are untested for lack of access — no claim is made about them.
