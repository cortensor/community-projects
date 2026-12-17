# Status

Updated 2026-12-16. Prepared locally; not published by this edit.

- SDK: `openminion==0.1.27`
- Tests: 70 passing
- Findings: 22 numbered findings, F1 to F22
- Demo: https://youtu.be/WZZWMHsCNjQ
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

Update 2026-12-17: 90 tests, benchmark upgraded: 90 labelled closed issues frozen before the run, v2 calibrated ensemble 70.0 percent (63/90) against 52.2 percent keyword baseline; v3 preregistered negative result 68.9 percent, feature recall 45 percent, weak spot secondary category; frozen 36 subset 66.7 percent, docs recall 41.7 to 66.7 percent, upstream issue 1230 filed, demo https://youtu.be/WZZWMHsCNjQ

Quorum and chat update 2026-12-17: multi router voting Portal Gemma, Gemini and Groq with dissent and latency preserved, recorded four items three unanimous one Gemini 503 absorbed, maintainer chat grounded answers, POST /quorum and POST /chat, 90 tests. See docs/QUORUM_CHAT.md in the main repo.
