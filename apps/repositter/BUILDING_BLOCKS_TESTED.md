# Building Blocks Tested

Updated 2026-12-16. SDK `openminion==0.1.27`, 80 tests passing,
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
