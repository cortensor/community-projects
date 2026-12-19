# Building Blocks Tested

Updated Dec 19, 2026. Closure state: 646 tests are collected, the offline evidence verifier passes 28/28, CI green, deploy green, Pages green, and the live probe suite passes 108/108. The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. SDK `openminion==0.1.27`, all stages proven. Hosted demo video: https://youtu.be/sZb9w1C5e04 DoraHacks: https://dorahacks.io/build/51339 Repo: https://github.com/Godson-droid/repositter

Classify configures Portal Gemma first server side and starts the Gemini hedge after 5 seconds. A live classify call returned HTTP 200 in 9.965 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success. Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason.

## Blocks tested

1. Persistent memory records decisions, supports memory search, and is verified by read back. The closed loop turns a maintainer correction into durable memory for the next similar case.
2. Bounded delegated subagents run the triage stages with a hard budget. The budget guard counts true model requests.
3. Typed outputs keep classification structured as a `TriageReport`, with JSON salvage plus orchestrator owned identity fields.
4. Skills are ingested and admitted through the SDK skill path. F2 was narrowed in issue 1275: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.
5. Sessions carry the approval thread, so propose can hold with 0 writes and approved resume can execute exactly 1 mock write and 0 real GitHub writes.
6. Policy gated dangerous writes stay behind human approval. Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof, read back from GitHub.
7. Multi router quorum votes the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent, records ties, and supports deadline mode. Groq is not hosted and is not a hosted voter.
8. Maintainer chat has multi turn memory, answers from recorded decisions, compares views, adds correction notes, and never executes a write.
9. Portal Gemma is configured first server side for classify; Groq is not hosted, OpenRouter code is not configured on the hosted service, and no hosted Portal completion is claimed. Token budget 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty. Budget 512 or more for structured Gemma replies.

## Benchmarks and negatives

Benchmark v4 scored 81.1 percent overall (73/90) with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.3 percent (13/30), and v8 ran 103 rows with zero promotions and the guard never fired. The negatives are published, not hidden.

## Findings

The findings matrix has 22 findings, with 1 confirmed merged, 5 filed upstream (issues 1230, 1275, 1280, 1281, 1304), 14 self reported, and 2 historical. F2 is narrowed as described above in https://github.com/openminion/openminion/issues/1275


## Update Dec 19, 2026: visuals, market, fallback, question guard

646 tests are collected. Visuals are in `docs/assets` in the main repo (proof at a glance, findings matrix, closed loop, hosted classify hedge; index https://github.com/Godson-droid/repositter/blob/main/docs/VISUALS.md) and shown on DoraHacks BUIDL 51339. Market and proposed pricing are in https://github.com/Godson-droid/repositter/blob/main/docs/MARKET_AND_PRICING.md (proposed pricing, not claimed revenue). Portal fallback is disclosed when the subagent route produces a report, and a question guard is included, along with silent no-op and secret hardening.

Update Dec 19, 2026: RepoSitter main 58059b7, CI 145 green. Render and Pages dashboards read back 646 tests, v6 completed 33 of 56 with 23 errors counted wrong, current video https://youtu.be/sZb9w1C5e04. Quorum grace 15 seconds is live inside the 90 second ceiling; live quorum 200 in 15.933 seconds, closed loop 200 in 15.899 seconds, pending Portal recorded grace exceeded, not success or dissent. Review deductions closed and unclosable: https://github.com/Godson-droid/repositter/blob/main/docs/REVIEW_DEDUCTIONS_CLOSURE.md Zero external users, revenue and stars stated plainly.


V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly. Current count is 646 tests. Findings are 1 confirmed merged, 5 filed upstream, 14 self reported and 2 historical; F1 is a duplicate, issue 1157. No hosted Portal success is claimed.


## Consistency update Dec 19, 2026

Findings remain 22 numbered findings: F9 is the maintainer confirmed finding through merged fix PR 815; 5 filed upstream including F16 as issue 1304, 14 self reported with local artifacts, and 2 historical. F1 is a duplicate of existing issue 1157 and is not confirmed.

Relay: 624 chat completions averaging 17.96 seconds, window 15 Nov 2026 to 18 Dec 2026 UTC.

Portal timings together: fast dated calls were 9.965s classify smoke on 18 Dec 2026 and 5.68s classify plus 15.933s quorum on 19 Dec 2026, carried by Gemini; Portal completion wait attempts were three classify Gemini hedged wins around 65.7 to 66.3 seconds and a Portal-wait quorum grace exceeded after 70.848 seconds, Portal was not counted, and no hosted Portal completion is claimed.

Historical local route labels: OpenRouter and Groq are historical local routes, not current hosted routes; current hosted routes are Portal plus Gemini.

Filed upstream issues: https://github.com/openminion/openminion/issues/1230 https://github.com/openminion/openminion/issues/1275 https://github.com/openminion/openminion/issues/1280 https://github.com/openminion/openminion/issues/1281 https://github.com/openminion/openminion/issues/1304


Consistency update, 19 Dec 2026: filed upstream mapping is F19 mechanism issue 1230, F2 issue 1275, F7 issue 1280, F4 and F8 issue 1281, and F16 issue 1304 only. Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, November records soft deleted by confidence decay. Relay pairing: OpenRouter ran cohere/north-mini-code:free in the November shakedown, Groq ran openai/gpt-oss-120b in later local runs, both historical and not hosted; current hosted route is Portal Gemma plus Gemini. Relay total is 624 chat completions across the full 15 Nov to 18 Dec 2026 UTC window averaging 17.96 seconds; the 50 per day figure was the historical OpenRouter free tier cap, not a daily count.


Consistency update, 19 Dec 2026: current proof wording is 646 collected tests passing. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding.


Portal completion update, 19 Dec 2026: a genuine hosted Portal completion landed, request 585f82e266c04223, winner portal-gemma, portal_completion_achieved true, 71.753 seconds, completion chatcmpl-889, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters at max_tokens 768, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict. Earlier fast calls and wait attempts carried by Gemini remain dated history. Current demo video: https://youtu.be/sZb9w1C5e04
