# Status

Updated Dec 18 2026.

1. SDK: `openminion==0.1.27`, all stages proven
2. Tests: 102 passing
3. Findings: 22 numbered findings, F1 to F22
4. Verifier: offline evidence verifier 23/23
5. CI: run 113 green
6. Demo: https://youtu.be/s-pxa3iJuQ8
7. Repo: https://github.com/Godson-droid/repositter
8. Dashboard: https://godson-droid.github.io/repositter/
9. DoraHacks BUIDL: https://dorahacks.io/build/51339
10. Community PR: https://github.com/cortensor/community-projects/pull/224

Repo, dashboard and Dora links are current. The dashboard is interactive.

Proven on SDK 0.1.27: deterministic scan of 25 open items, typed classify for PR #1202, record with caught silent refusal retry and store read back, propose held at the policy confirmation gate with zero writes, and approved resume with exactly one mock write and zero real GitHub writes.

Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Signed in Portal key creation was proven. Low token budgets returned empty reasoning plus HTTP 429 and 503. `max_tokens` 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty (F21). Usable Gemma classification is proven in the Portal playground. The pipeline classifies via Portal Gemma when `CORTENSOR_API_KEY` is set, with `max_tokens` floored at 512, retry at 1024, and subagent fallback (F22). No key is stored in repo, proof, or bundle.

Quorum and chat: multi router quorum voting uses Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent, shows ties instead of forcing a winner, and applies a deadline. Portal live votes were crash bug 0.98, docs docs 0.98 and webhook retries feature 0.98, all unanimous. Polling was majority question 0.90 with Gemini and Groq feature dissent preserved. Maintainer chat answers from the triage record, can compare verdicts and surface correction notes, has multi turn memory, and never writes to GitHub. Writes still wait for the approval gate. See `docs/QUORUM_CHAT.md` in the main repo.

Benchmark: frozen 90 labelled issues. V2 scored 70.0 percent (63/90) against a 52.2 percent baseline and the v3 preregistered negative at 68.9 percent is kept. An untouched holdout of 33 items scored 48.5 percent (16/33), reported as the generalization gap. V4 scored 81.1 percent overall (73/90) with feature recall 95 percent (19/20). V5 is a mixed negative with docs recall 61.5 percent (8/13) and question recall 9.5 percent (2/21). The earlier overall accuracy claim for v5 is not used because it is unverified. V6 was a blocked negative and later completed 33 of 56 items with 23 errors and question recall 8.3 percent. V7 used a fresh holdout of 54 items with question recall 43.3 percent (13/30), secondary question recall 73.3 percent (22/30), guard exploratory accuracy 50 percent (27/54), and docs recall 66.7 percent (8/12). V8 fresh guard confirmation neutral across 103 rows in 16 fresh repositories, guard never fired and remains unconfirmed. See `docs/BENCHMARK.md` and `docs/PREREGISTRATION.md` in the main repo.

Upstream: issue 1230 narrowing is on hold for the maintainer. Issue 805 remains open and PR 815 is merged.

Findings matrix: 1 maintainer confirmed with merged fix, 2 filed upstream without maintainer confirmation, 17 self reported, 2 historical. F2 issue 1275 filed after duplicate search, related 329 closed and 1159 distinct. Dashboard Classify live uses a locally run endpoint with judge own key, hosted page exposes no key.
