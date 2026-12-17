# Status

Updated 2026-12-16. Prepared locally; not published by this edit.

- SDK: `openminion==0.1.27`
- Tests: 56 passing
- Findings: 22 numbered findings, F1 to F22
- Demo: https://youtu.be/XEXhUsdk2YQ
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

Upstream issue already filed: https://github.com/openminion/openminion/issues/1230 (Groq tool names leaking into submit_output-only internal calls).

## Benchmark (Dec 17)

36 labelled closed issues from four public repositories: RepoSitter 63.9% accuracy (23/36) vs 50.0% keyword baseline, 100% bug recall, 1.648s mean latency, $0.2913 per 1,000 issues. Multi-repo scan: 25 + 25 items, plus a live classify endpoint. 68 tests. Details: https://github.com/Godson-droid/repositter/blob/main/docs/BENCHMARK.md Proof: runs/benchmark/proof.json in the main repo. Demo: https://youtu.be/XEXhUsdk2YQ
