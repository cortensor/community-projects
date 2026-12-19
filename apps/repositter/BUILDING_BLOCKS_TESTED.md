# Building Blocks Tested

Closure state: 646 collected tests passing, the offline evidence verifier passes 28/28, CI green, deploy green, Pages green, and the live probe suite passes 108/108. The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. SDK `openminion==0.1.27`, all stages proven. Hosted demo video: https://youtu.be/sZb9w1C5e04 DoraHacks: https://dorahacks.io/build/51339 Repo: https://github.com/Godson-droid/repositter

In default fast classify, Portal Gemma is configured first server side and the Gemini hedge starts after 5 seconds. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout. A genuine hosted Portal completion landed on 19 Dec 2026 in request 585f82e266c04223 in 71.753 seconds, completion chatcmpl-889, winner portal-gemma, portal_completion_achieved true, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict.

Earlier Gemini-carried calls and wait attempts are dated history only: a 9.965-second classify smoke on 18 Dec 2026, a 5.68-second classify and a 15.933-second quorum on 19 Dec 2026, three classify Gemini hedged wins around 65.7 to 66.3 seconds on 19 Dec 2026, and a Portal-wait quorum grace exceeded after 70.848 seconds on 19 Dec 2026 with Portal not counted. A Gemini fallback win, a hedged-out Portal, or a grace-exceeded Portal is not Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason.

## Blocks tested

1. Persistent memory records decisions, supports memory search, and is verified by read back. The closed loop turns a maintainer correction into durable memory for the next similar case.
2. Bounded delegated subagents run the triage stages with a hard budget. The budget guard counts true model requests.
3. Typed outputs keep classification structured as a `TriageReport`, with JSON salvage plus orchestrator owned identity fields.
4. Skills are ingested and admitted through the SDK skill path. F2 was narrowed in issue 1275: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.
5. Sessions carry the approval thread, so propose can hold with 0 writes and approved resume can execute exactly 1 mock write and 0 real GitHub writes.
6. Policy gated dangerous writes stay behind human approval. Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof, read back from GitHub.
7. Multi router quorum votes the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent, records ties, and supports deadline mode. Groq is not hosted and is not a hosted voter.
8. Maintainer chat has multi turn memory, answers from recorded decisions, compares views, adds correction notes, and never executes a write.
9. Portal Gemma is configured first server side for classify; Groq is not hosted and OpenRouter code is not configured on the hosted service. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout, and request 585f82e266c04223 landed in 71.753 seconds as chatcmpl-889 with Gemini not started. Earlier token budget probes are dated history: 512 returned usable bug JSON, 1024 returned usable docs JSON, and 128 stayed empty.

## Benchmarks and negatives

Benchmark v4 scored 81.1 percent overall (73/90) with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.3 percent (13/30), and v8 ran 103 rows with zero promotions and the guard never fired. The v12 benchmark is a negative result: no promotion, with weak fresh-holdout performance and weak question recall. The negatives are published, not hidden.

V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly.

## Findings

The findings matrix has 22 numbered findings: 1 maintainer confirmed, 5 filed upstream, 14 self reported with local artifacts, and 2 historical. F9 is the maintainer confirmed finding through merged fix PR 815. F1 is a duplicate of existing issue 1157 and is not confirmed. The filed upstream mapping is the invented tool mechanism component of compound F19 as issue 1230, F2 as issue 1275, F7 as issue 1280, F4 and F8 as issue 1281, and F16 as issue 1304 only. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding. F2 is narrowed as described above in https://github.com/openminion/openminion/issues/1275

Findings arithmetic: five filed issues touch six finding labels because F4 and F8 share issue 1281 and the invented tool mechanism component of compound F19 is filed as issue 1230 while compound F19 remains in self reported bucket.

## Relay, memory, visuals and market

Relay: 624 chat completions averaging 17.96 seconds across the full 15 Nov 2026 to 18 Dec 2026 UTC window. OpenRouter ran cohere/north-mini-code:free in the November shakedown and Groq ran openai/gpt-oss-120b in later local runs; both are historical local routes, not current hosted routes. The 50 per day figure was the historical OpenRouter free tier cap, not a daily count.

Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, with November records soft deleted by confidence decay.

Nine visuals are in `docs/assets` in the main repo: proof at a glance, findings matrix, closed loop, hosted classify hedge, and dashboard desktop, triage, approval gate, findings and mobile views.

Zero external users. Proposed pricing is untested. No revenue is claimed. On 19 Dec 2026, Alex Chernysh replied declining a pilot for now, praised the honest benchmarks and human approval, gave RepoSitter its first GitHub star (star count 1), and added it to the Awesome Misfit Machines catalog: https://sipyourdrink-ltd.github.io/awesome-misfit-machines/ . That is not a pilot completion, user, revenue or pricing evidence.
