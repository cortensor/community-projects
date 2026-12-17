# Status

Updated 2026-12-16. Prepared locally; not published by this edit.

- SDK: `openminion==0.1.27`
- Tests: 68 passing
- Findings: 22 numbered findings, F1 to F22
- Demo: https://youtu.be/A8kSJLWZbfE
- Dashboard: https://godson-droid.github.io/repositter/
- BUIDL: https://dorahacks.io/build/51339
- Community PR: https://github.com/cortensor/community-projects/pull/224
  (open, awaiting code owner review at last check)

Proven on SDK 0.1.27: deterministic scan of 25 open items, typed
classify for PR #1202, record with caught silent refusal retry and
store read back, propose held at the policy confirmation gate with
zero writes, and approved resume with exactly one mock write and zero
real GitHub writes (`runs/run-0127-propose-resume-proof/`).

Portal/Gemma: signed in Portal key created. Low token budgets
returned empty reasoning plus HTTP 429 and 503; max_tokens 512
returned usable bug JSON and 1024 usable docs JSON, while 128 stayed
empty (F21). Usable Gemma classification is proven in the Portal
playground; the pipeline classifies via Portal Gemma when CORTENSOR_API_KEY is set (max_tokens floored at 512) with subagent fallback. No key
stored in repo, proof, or bundle. Offline verifier: 11 checks.

Update 2026-12-17: 68 tests, benchmark 63.9 percent on 36 labelled issues against 50.0 percent keyword baseline, upstream issue 1230 filed, demo https://youtu.be/A8kSJLWZbfE
