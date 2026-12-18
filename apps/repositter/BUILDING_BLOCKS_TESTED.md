# Building Blocks Tested

Updated Dec 18 2026. Closure state: 617 tests are collected, the offline evidence verifier passes 28/28, CI run 135 is green, deploy run 46 is green, Pages run 52 is green, and the live probe suite passes 108/108. The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. SDK `openminion==0.1.27`, all stages proven. Hosted demo video: https://youtu.be/-1R9VBXWsZA DoraHacks: https://dorahacks.io/build/51339 Repo: https://github.com/Godson-droid/repositter

Classify keeps Portal as the primary route and starts the Gemini hedge after 20 seconds. A live classify call returned HTTP 200 in 20.8 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success. Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason.

## Blocks tested

1. Persistent memory records decisions, supports memory search, and is verified by read back. The closed loop turns a maintainer correction into durable memory for the next similar case.
2. Bounded delegated subagents run the triage stages with a hard budget. The budget guard counts true model requests.
3. Typed outputs keep classification structured as a `TriageReport`, with JSON salvage plus orchestrator owned identity fields.
4. Skills are ingested and admitted through the SDK skill path. F2 was narrowed in issue 1275: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.
5. Sessions carry the approval thread, so propose can hold with 0 writes and approved resume can execute exactly 1 mock write and 0 real GitHub writes.
6. Policy gated dangerous writes stay behind human approval. A real write attempt did not land because the credential was stale, and no real write success is claimed. The documented judge token route remains the path to retry that write with a fresh token under approval.
7. Multi router quorum votes Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent, records ties, and supports deadline mode. Groq is one voter, not the primary route.
8. Maintainer chat has multi turn memory, answers from recorded decisions, compares views, adds correction notes, and never executes a write.
9. Portal Gemma is the primary classify route. Token budget 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty. Budget 512 or more for structured Gemma replies.

## Benchmarks and negatives

Benchmark v4 scored 81.1 percent overall (73/90) with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.5 percent, and v8 ran 103 rows with zero promotions and the guard never fired. The negatives are published, not hidden.

## Findings

The findings matrix has 22 findings, with 1 confirmed merged, 2 filed upstream with no maintainer confirmation claimed, 17 self reported, and 2 historical. F2 is narrowed as described above in https://github.com/openminion/openminion/issues/1275
