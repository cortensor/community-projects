# What We Learned

Updated Dec 18 2026. Twenty two numbered findings, F1 to F22, are in `FINDINGS.md` in https://github.com/Godson-droid/repositter . SDK `openminion==0.1.27`, all stages proven, 106 tests passing, offline evidence verifier 23/23, and CI run 119 green. Final video: https://youtu.be/s-pxa3iJuQ8 . Interactive dashboard: https://godson-droid.github.io/repositter/ . DoraHacks: https://dorahacks.io/build/51339 . Repo, dashboard and Dora links are current.

Highlights:

1. One run costs far more model requests than its visible tool calls, so every request is logged and budgeted.
2. A run can report success while doing nothing. Stages are judged by tool calls or read back, never by absence of an error. The record stage on SDK 0.1.27 proved this again and landed on retry.
3. Free tier limits differ by provider. Relay side pacing sized from limit headers helps quorum voters such as Groq stay within limits, while Portal Gemma is the primary classify route and its recorded quorum vote is preserved.
4. An ingested skill is invisible until admitted, and nothing says so.
5. Typed outputs are fragile with small free models. JSON salvage plus orchestrator owned identity fields keeps reports usable.
6. Tool names in agent instructions can leak into SDK internal decision calls. Scan is deterministic by default and agent scan is opt in.
7. The memory operator CLI could not run in the standard layout. Issue 805 remains open and fix PR 815 is merged.
8. Approval resume is proven on SDK 0.1.27. Propose held with zero writes, approval resumed the same thread, exactly one mock write executed, and zero real GitHub writes occurred.
9. Portal Gemma (F21): Gemma reasoning starves low token budgets. Empty reasoning and 429 or 503 capacity attempts came first. Raising `max_tokens` to 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty. Budget 512 or more for structured Gemma replies. The pipeline classifies via Portal Gemma with subagent fallback (F22).
10. Multi router quorum preserves dissent and applies a deadline. Maintainer chat has multi turn memory and never writes.

Benchmark lessons: v4 scored 81.1 percent overall (73/90) with feature recall 95 percent (19/20). V5 is a mixed negative with docs recall 61.5 percent (8/13) and question recall 9.5 percent (2/21). The earlier overall accuracy claim for v5 is not used because it is unverified. V6 was a blocked negative and later completed 33 of 56 items with 23 errors and question recall 8.3 percent. V7 used a fresh holdout of 54 items with question recall 43.3 percent (13/30), secondary question recall 73.3 percent (22/30), guard exploratory accuracy 50 percent (27/54), and docs recall 66.7 percent (8/12). V8 fresh guard confirmation neutral across 103 rows in 16 fresh repositories, guard never fired and remains unconfirmed.

Upstream issue 1230 narrowing is on hold for the maintainer.

Findings matrix: 1 maintainer confirmed with merged fix, 2 filed upstream without maintainer confirmation, 17 self reported, 2 historical. F2 issue 1275 filed after duplicate search, related 329 closed and 1159 distinct. Dashboard Classify live uses a locally run endpoint with judge own key, hosted page exposes no key.
