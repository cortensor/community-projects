# Status

Updated 2026-12-16. Prepared locally; not published by this edit.

- SDK: `openminion==0.1.27`
- Tests: 52 passing
- Findings: 21 numbered findings, F1 to F21
- Demo: https://youtu.be/5-HeD0r-clk
- Dashboard: https://godson-droid.github.io/repositter/
- BUIDL: https://dorahacks.io/build/51339
- Community PR: https://github.com/cortensor/community-projects/pull/224
  (open, awaiting code owner review at last check)

Proven on SDK 0.1.27: deterministic scan of 25 open items, typed
classify for PR #1202, record with caught silent refusal retry and
store read back, propose held at the policy confirmation gate with
zero writes, and approved resume with exactly one mock write and zero
real GitHub writes (`runs/run-0127-propose-resume-proof/`).

Portal/Gemma: signed in Portal key created; authenticated Gemma
attempts returned HTTP 200 with empty reasoning and usable JSON at max_tokens 512+ on retry,
plus HTTP 429 and HTTP 503 (F21). No usable typed JSON classifier
route claimed; no key stored in repo, proof, or bundle.

Update 2026-12-16: 56 tests, JUDGE offline 11 checks, setup own key, Portal Gemma usable JSON at max_tokens 512 and 1024.
