# Building Blocks Tested

Updated 2026-12-17. SDK `openminion==0.1.27`, 102 tests passing,
22 numbered findings (F1 to F22). Full evidence is in `FINDINGS.md`
in https://github.com/Godson-droid/repositter

1. Agent execution with typed outputs, fresh sessions, run ids, and
   telemetry.
2. Real hosted model on the free tier through a loopback relay that
   logs every request (Groq primary route, Gemini and OpenRouter
   wired as earlier routes).
3. Custom tools: read only fetch tool and dangerous propose write
   tool gated by policy.
4. Built in skill tools with a rubric skill ingested and admitted
   before use.
5. Persistent memory: one fact record per triaged item, read back by
   later runs; record stage verified by store read back after a
   caught silent refusal retry on SDK 0.1.27.
6. Bounded subagent delegation returning a validated typed
   TriageReport (live classify for PR #1202 on SDK 0.1.27).
7. Sessions: cross run state in memory, not session context.
8. Permissions and policy: memory writes auto approved by rule;
   GitHub writes held for human approval. Propose held with zero
   writes and approved resume executed exactly one mock write with
   zero real GitHub writes on SDK 0.1.27
   (`runs/run-0127-propose-resume-proof/`).
9. Diagnostics: doctor checks, run ids, telemetry, relay request log.
10. Cortensor Portal gateway: public health, key gated model access,
    signed in Portal key creation, and authenticated Gemma attempts.
    Low token budgets returned empty reasoning plus HTTP 429 and 503;
    max_tokens 512 returned usable bug JSON and 1024 usable docs JSON,
    while 128 stayed empty (F21). Usable Gemma classification is proven
    in the Portal playground; the pipeline classifies via Portal Gemma
    when CORTENSOR_API_KEY is set (max_tokens floored at 512, retry
    1024, subagent fallback, F22). No key stored in repo, proof, or bundle.

V4 taxonomy update 2026-12-17: 93 tests passing, offline evidence verifier 20/20 checks. Frozen 90-issue benchmark v4 taxonomy 81.1 percent (73/90), feature recall 95 percent (19/20); v2 70.0 percent and the v3 preregistered negative 68.9 percent are kept. Untouched 33-item holdout 48.5 percent (16/33) is reported as the generalization gap. See docs/BENCHMARK.md and docs/PREREGISTRATION.md in the main repo.

V5 docs/question update 2026-12-17: 96 tests passing, offline evidence verifier 21/23 checks. Frozen 90-issue benchmark rerun with the pre-registered v5 taxonomy (docs/question cues, checkpointed, 90/90, 0 errors, all Portal Gemma): 80.0% accuracy (72/90), one issue below v4 81.1% (73/90), so v4 stays the headline and v5 is reported as a mixed negative. Docs recall 61.5% (8/13) and question recall 9.5% (2/21), both below the 50% targets; docs precision 72.7%, question precision 100%. Mean classify latency 5.957 seconds (median 5.677, p95 8.524). Full evidence in docs/BENCHMARK.md and runs/benchmark/proof-v5.json in https://github.com/Godson-droid/repositter (commit f515655).

V7 question update 2026-12-17: 102 tests passing, offline evidence verifier 23/23 checks. Repo label semantics preregistered in docs/PREREGISTRATION.md section 9; fresh holdout 54 items, 0 errors: question recall 43.3% (13/30), secondary question recall 73.3% (22/30), docs guard exploratory accuracy 50.0% (27/54). Headline stays v4 taxonomy 81.1% (73/90); v5 mixed negative kept. Full evidence in docs/BENCHMARK.md in https://github.com/Godson-droid/repositter (commit 3ae710a).
