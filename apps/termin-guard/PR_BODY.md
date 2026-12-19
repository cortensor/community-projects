# [Hackathon #5] feat(apps): add termin-guard (v0.1.0, MIT, openminion==0.1.27)

Add **TerminGuard** (`apps/termin-guard`): an OpenMinion agent for a small
Indonesian architect approving a contractor's *termin* (progress-payment)
claim. **The model explains; the tool decides the money.**

- **Standalone repository:** https://github.com/jkislew/termin-guard
- **Demo video (1–5 min):** https://github.com/jkislew/termin-guard/blob/main/docs/termin-guard-demo.mp4

## What it does
Given a contract milestone schedule, a claimed percentage, and an evidence
list, a deterministic tool computes earned/payable % of contract and holds
50% when required evidence is missing (example: structure 80% claimed, rebar
checklist missing → earned 28%, payable 14%, `PARTIAL`). The agent must call
the tool first and quote its verdict exactly; the report write is a
`dangerous=True` tool behind `approval_callback`.

## OpenMinion building blocks
Agent execution, providers (zero-key OpenAI-compatible default for judge
reproducibility; native `CortensorProviderConfig` via `--provider cortensor`,
no Portal key available so no live Cortensor run claimed), `@tool`
READ_ONLY vs dangerous, approval permissions, sessions (`session_id`+resume),
bundled `SKILL.md`, diagnostics (`doctor`). Plus a stdlib pacing proxy for the
zero-key endpoint's 1-reply/45s free limit.

## Evidence
- 9 pytest tests (core money math + executable SDK findings)
- Live run transcript `docs/live-run-1.txt`: zero-key upstream alias bug
  blocks system/tool-bearing requests (curl-reproduced); plain chat verified.
  Deterministic workflow + tests verified; retry or Portal key for full run.
- `BUILDING_BLOCKS_TESTED.md` with 5 reproducible rough edges: empty-config
  late validation, profile `name` becoming profile id, 90s turn timeout vs
  provider timeout, IPv6 `NO_PROXY` breaking provider HTTP
- `WHAT_WE_LEARNED.md` with 5 actionable recommendations

## Checklist
- [x] Public source repo + README with setup/run instructions
- [x] OpenMinion SDK workflow explanation
- [x] Working example (`examples/claim.json`)
- [x] 1–5 minute demo video (link above)
- [x] Building Blocks Tested note
- [x] What We Learned note
