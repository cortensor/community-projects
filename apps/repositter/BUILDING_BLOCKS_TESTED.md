# Building Blocks Tested

Updated Dec 18 2026. SDK `openminion==0.1.27`, all stages proven, 106 tests passing, 22 numbered findings (F1 to F22), offline evidence verifier 23/23, and CI run 119 green. Full evidence is in `FINDINGS.md` in https://github.com/Godson-droid/repositter

1. Agent execution with typed outputs, fresh sessions, run ids, and telemetry.
2. Real hosted models through a loopback relay that logs every request. Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Gemini and Groq vote in multi router quorum, and OpenRouter was wired as an earlier route.
3. Custom tools: read only fetch tool and dangerous propose write tool gated by policy.
4. Built in skill tools with a rubric skill ingested and admitted before use.
5. Persistent memory: one fact record per triaged item, read back by later runs. Record stage verified by store read back after a caught silent refusal retry on SDK 0.1.27.
6. Bounded subagent delegation returning a validated typed TriageReport, with live classify for PR #1202 on SDK 0.1.27.
7. Sessions: cross run state in memory, not session context.
8. Permissions and policy: memory writes auto approved by rule and GitHub writes held for human approval. Propose held with zero writes and approved resume executed exactly one mock write with zero real GitHub writes on SDK 0.1.27.
9. Diagnostics: doctor checks, run ids, telemetry, and relay request log.
10. Cortensor Portal gateway: public health, key gated model access, signed in Portal key creation, and authenticated Gemma attempts. Low token budgets returned empty reasoning plus HTTP 429 and 503. `max_tokens` 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty (F21). Usable Gemma classification is proven in the Portal playground. The pipeline classifies via Portal Gemma when `CORTENSOR_API_KEY` is set, with `max_tokens` floored at 512, retry at 1024, and subagent fallback (F22). No key is stored in repo, proof, or bundle.
11. Quorum, chat and dashboard: multi router quorum preserves dissent and applies a deadline. Maintainer chat has multi turn memory and never writes. The dashboard is interactive at https://godson-droid.github.io/repositter/

Benchmark: frozen 90 labelled issues. V4 scored 81.1 percent overall (73/90) with feature recall 95 percent (19/20). V5 is a mixed negative with docs recall 61.5 percent (8/13) and question recall 9.5 percent (2/21). The earlier overall accuracy claim for v5 is not used because it is unverified. V6 was a blocked negative and later completed 33 of 56 items with 23 errors and question recall 8.3 percent. V7 used a fresh holdout of 54 items with question recall 43.3 percent (13/30), secondary question recall 73.3 percent (22/30), guard exploratory accuracy 50 percent (27/54), and docs recall 66.7 percent (8/12). V8 fresh guard confirmation neutral across 103 rows in 16 fresh repositories, guard never fired and remains unconfirmed. See `docs/BENCHMARK.md` and `docs/PREREGISTRATION.md` in the main repo.

Links: final video https://youtu.be/s-pxa3iJuQ8 and DoraHacks https://dorahacks.io/build/51339 . Repo, dashboard and Dora links are current. Upstream issue 1230 narrowing is on hold for the maintainer. Issue 805 remains open and PR 815 is merged.

Findings matrix: 1 maintainer confirmed with merged fix, 2 filed upstream without maintainer confirmation, 17 self reported, 2 historical. F2 issue 1275 filed after duplicate search, related 329 closed and 1159 distinct. Dashboard Classify live uses a locally run endpoint with judge own key, hosted page exposes no key.
