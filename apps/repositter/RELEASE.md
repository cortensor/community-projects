# Release

RepoSitter, Cortensor Hackathon #5 entry, updated Dec 18 2026.

1. Repository: https://github.com/Godson-droid/repositter
2. Dashboard: https://godson-droid.github.io/repositter/
3. Demo video: https://youtu.be/s-pxa3iJuQ8
4. DoraHacks BUIDL: https://dorahacks.io/build/51339
5. SDK: `openminion==0.1.27`
6. Tests: 102 passing
7. Findings: 22 numbered findings, F1 to F22
8. Verifier: offline evidence verifier 23/23
9. CI: run 113 green

Repo, dashboard and Dora links are current. The dashboard is interactive.

This release state includes scan, classify, record and propose proof on SDK 0.1.27, with all stages proven. Approved resume executed exactly one mock write with zero real GitHub writes. Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Portal evidence includes usable JSON at `max_tokens` 512 and 1024, empty output at 128, pipeline classify via Portal Gemma when the key is set, and subagent fallback (F21 and F22).

Quorum and chat: multi router quorum voting uses Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent and latency, shows ties instead of forcing a winner, and applies a deadline. Portal live votes were crash bug 0.98, docs docs 0.98 and webhook retries feature 0.98, all unanimous. Polling was majority question 0.90 with Gemini and Groq feature dissent preserved. Maintainer chat has multi turn memory and never writes. See `docs/QUORUM_CHAT.md` in the main repo.

Benchmark: frozen 90 labelled issues. V2 scored 70.0 percent (63/90) against a 52.2 percent baseline and the v3 preregistered negative at 68.9 percent is kept. An untouched holdout of 33 items scored 48.5 percent (16/33), reported as the generalization gap. V4 scored 81.1 percent overall (73/90) with feature recall 95 percent (19/20). V5 is a mixed negative with docs recall 61.5 percent (8/13) and question recall 9.5 percent (2/21). The earlier overall accuracy claim for v5 is not used because it is unverified. V6 was a blocked negative and later completed 33 of 56 items with 23 errors and question recall 8.3 percent. V7 used a fresh holdout of 54 items with question recall 43.3 percent (13/30), secondary question recall 73.3 percent (22/30), guard exploratory accuracy 50 percent (27/54), and docs recall 66.7 percent (8/12). V8 fresh guard confirmation neutral across 103 rows in 16 fresh repositories, guard never fired and remains unconfirmed. See `docs/BENCHMARK.md` and `docs/PREREGISTRATION.md` in the main repo.

Upstream: issue 1230 narrowing is on hold for the maintainer. Issue 805 remains open and PR 815 is merged.

Findings matrix: 1 maintainer confirmed with merged fix, 2 filed upstream without maintainer confirmation, 17 self reported, 2 historical. F2 issue 1275 filed after duplicate search, related 329 closed and 1159 distinct. Dashboard Classify live uses a locally run endpoint with judge own key, hosted page exposes no key.
