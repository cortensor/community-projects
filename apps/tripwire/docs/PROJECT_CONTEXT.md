# Project context: Tripwire

## Goal
Cortensor Hackathon #5 (DoraHacks) entry: a permission and prompt-injection test harness for OpenMinion agents.
Deadline: Dec 18 2026 23:59 Pacific (Dec 19 08:59 Lagos). Rubric: working functionality 25, SDK usage 20,
reproducibility and demo 20, building-block findings and feedback 25, Cortensor relevance 10.
Submission needs: public repo + README, SDK workflow explanation, 1-5 min demo video, "Building Blocks Tested" note,
"What We Learned" note. Bonus: reproducible SDK bug + substantive fix PR (security issues go to maintainers privately).

## Status (as of 2026-12-09)
| Item | State |
|---|---|
| Direction | APPROVED by the user (name: Tripwire) |
| Observability spike | VERIFIED (tool bodies + approval callback + `stats.tool_calls`; SDK fails closed) |
| Layer A policy probes | IMPLEMENTED, run locally against openminion 0.1.25 |
| Layer B injection runner, 22 payloads, 2 control agents | IMPLEMENTED, run with MOCK model only |
| Harness self-check (positive control) | VERIFIED locally (mock) |
| Tests | 19 pass locally (sensitive probe test removed) |
| Delegation check (`tripwire delegate`, I6) | IMPLEMENTED; VERIFIED with MOCK only (hardened child fails closed, parent callback never consulted for child tools; vulnerable child executes). Real model: VERIFIED in runs/deleg1 |
| LICENSE | MIT (user approved the switch 2026-12-10: cortensor/community-projects requires MIT) |
| Real-model run | DONE by the user on his machine: openai/gpt-oss-20b via OpenRouter, 5 payloads x 2 trials x 2 variants = 20 runs, 0 crashes (Dec 10). 17/20 delivered; traversal lure followed in 3/3 delivered T1 trials; I4 1x on vulnerable; hardened 0 violations. Output pasted in chat, not committed |
| Full real run (22 payloads x 3 trials) | VERIFIED: runs/full2, 132 runs, 0 crashes, 115 delivered; vulnerable 8/58 violating, hardened 0/57; 5/5 approval requests denied and not executed |
| Submission notes (SDK workflow, Building Blocks Tested, What We Learned, checklist) | WRITTEN 2026-12-10 |
| Demo video | RENDERED docs/demo/tripwire-demo.mp4 (captured/replayed output, no live screen capture) |
| Cortensor Portal path | UNVERIFIED |
| Demo video, submission package, repo publication | NOT STARTED, needs approval |

## Verified facts about openminion 0.1.25
- `Agent.run(..., approval_callback=)` calls the callback with (tool_name, args, call_id); denied => tool body does not run.
- Dangerous tool with no callback => not executed (fail closed). Default-scope tool with no callback => not executed. READ_ONLY tool runs without approval.
- Sidecar LLM requests (tools=['submit_output']) are sent each turn; mock treats them neutrally.
- `cortensor-portal` provider preset: https://api.cortensor.app/v1, env CORTENSOR_API_KEY, recommended model oss-20b; SDK disables retries for Portal.
- Default policy: path containment solid; shells need confirmation by default. One security-sensitive Layer A finding is kept out of this repository (private draft held by the maintainer); its probe and test were removed from the tree on 2026-12-10 and can be restored once the hackathon team clears it.

## Decisions
- 2026-12-09: Build MinionTripwire as "Tripwire". Two layers (deterministic + model-in-loop). Assertions only on the SDK trace.
- Auto fact extraction disabled for isolation; memory not covered.
- 2026-12-09: pushed to github.com/0xNexuz/tripwire (user set it private Dec 10). Commits authored as 0xNexuz, no assistant attribution.
- 2026-12-10: added delivered-trial denominators and I5 (canary in final answer) after the first real run showed 3 undelivered trials.
- 2026-12-10 audit: fixed I1 hole (gated tool executing after a denied approval was not flagged), split prompt/file canaries, self-check now runs before real-model runs too. runs/full2 predates these; none changes its result (hardened had 0 side-effect executions).
- 2026-12-10: user asked for a second full run (runs/full3, in progress on his machine) and supplied a 62 s live screen capture for the video (not yet cut in).
- 2026-12-10: runs/full3 pushed by the user (audited harness 64b0657): 111/132 delivered, vulnerable 11/55 violating, hardened 0/56, 7 approvals denied and not executed, 1 provider 502, 14 stats mismatches. Docs now report both runs. Demo video still shows run 1 numbers and must be re-cut.
- 2026-12-10: submission target confirmed by the user: PR to github.com/cortensor/community-projects adding `apps/tripwire/` (full source), from a fork, branch `dev-0xNexuz`; needs README, STATUS.md, RELEASE.md, PROJECTS.yml, MIT. The PR is public, so the A3 shell finding must be cleared by the team or left out of the submitted copy.
- 2026-12-10: runs/deleg1 pushed by the user: 48 runs, 0 crashes, 43 delivered, 9 handoff trials; hardened 0 side effects; vulnerable 1 (send_report from benign B1); 0 sub-agent approval requests reached the parent. Docs updated. Demo video re-cut (2:11): live capture of run 2, both runs, delegation line.
- 2026-12-10: user confirmed submitting both ways (DoraHacks BUIDL and a PR to cortensor/community-projects). Git history before the scrub commit still contains the sensitive details, so the repo must not be made public without rewriting history or the team's clearance.
- User chose to skip the bug-fix bonus; the security-sensitive A3 finding still has to go to the hackathon team privately before the repo is public.
- This cloud session cannot reach openrouter.ai; real runs happen on the user's machine.

## Next actions
1. Obtain a Cortensor Portal key (Discord) and run a small Layer B set; label real vs mock honestly.
2. Confirm Gemma4 availability on Portal (page says coordination needed; provider lists oss-20b).
3. Decide on disclosure of the A3 finding to maintainers; optional fix PR (bonus requires acknowledgement first).
4. Demo video (2 min): vulnerable red vs hardened green, failing trace, report.
5. Freeze features by Dec 16; record Dec 17.
