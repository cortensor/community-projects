# What We Learned

Updated 2026-12-17. Twenty two numbered findings, F1 to F22, are in
`FINDINGS.md` in https://github.com/Godson-droid/repositter
SDK `openminion==0.1.27`, 102 tests passing.
Demo: https://youtu.be/s-pxa3iJuQ8

Highlights:

- One run costs far more model requests than its visible tool calls,
  so every request is logged and budgeted.
- A run can report success while doing nothing; stages are judged by
  tool calls or read back, never by absence of an error. The record
  stage on SDK 0.1.27 proved this again and landed on retry.
- Free tier limits differ by provider; relay side pacing sized from
  limit headers makes the Groq route survivable.
- An ingested skill is invisible until admitted, and nothing says so.
- Typed outputs are fragile with small free models; JSON salvage plus
  orchestrator owned identity fields keeps reports usable.
- Tool names in agent instructions can leak into SDK internal
  decision calls; scan is deterministic by default, agent scan opt in.
- The memory operator CLI could not run in the standard layout:
  issue 805 filed, fix PR 815 merged.
- Approval resume is proven on SDK 0.1.27: propose held with zero
  writes, approval resumed the same thread, exactly one mock write
  executed, zero real GitHub writes.
- Portal/Gemma (F21): Gemma reasoning starves low token budgets.
  Empty reasoning and 429/503 capacity attempts came first; raising
  max_tokens to 512 returned usable bug JSON and 1024 usable docs
  JSON, while 128 stayed empty. Budget 512 or more for structured
  Gemma replies. The pipeline classifies via Portal Gemma with subagent fallback.
- V5 docs/question cues: docs recall rose to 61.5% (8/13) but question recall collapsed to 9.5% (2/21) and overall accuracy slipped to 80.0% (72/90) from v4 81.1%; pre-registered negative, v4 stays headline. Mean classify latency 5.957 seconds.

V7 question update 2026-12-17: 102 tests passing, offline evidence verifier 23/23 checks. Repo label semantics preregistered in docs/PREREGISTRATION.md section 9; fresh holdout 54 items, 0 errors: question recall 43.3% (13/30), secondary question recall 73.3% (22/30), docs guard exploratory accuracy 50.0% (27/54). Headline stays v4 taxonomy 81.1% (73/90); v5 mixed negative kept. Full evidence in docs/BENCHMARK.md in https://github.com/Godson-droid/repositter (commit 3ae710a). Lesson: secondary-label question recall (73.3%) shows many question items are found under a secondary label, while primary-label recall (43.3%) and the exploratory docs guard (50.0%) stay reported separately, not as the headline.
