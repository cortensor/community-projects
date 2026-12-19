# What We Learned

Closure state: 646 tests are collected, the offline evidence verifier passes 28/28, CI green, deploy green, Pages green, and the live probe suite passes 108/108. The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. Hosted demo video: https://youtu.be/sZb9w1C5e04 DoraHacks: https://dorahacks.io/build/51339 Repo: https://github.com/Godson-droid/repositter

Classify configures Portal Gemma first server side (Groq is not hosted and OpenRouter code is not configured on the hosted service) and starts the Gemini hedge after 5 seconds. A live classify call returned HTTP 200 in 9.965 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success. That distinction is the lesson: a disclosed hedge protects the user experience, and honesty about which leg won protects the claim.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat. A maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake. Memory without correction is only storage. Correction with read back is learning the maintainer can audit.

Benchmark v4 ended at 81.1 percent accuracy (73/90) with feature recall 95.0 percent (19/20), up from v1 at 68.9 percent and the keyword baseline at 52.2 percent. The frozen 36 subset scored 70.0 percent with feature recall 45.0 percent, so it is kept as evidence that the remaining weakness is real. Question and docs recall remain weak.

Benchmark v5 is a mixed negative, preregistered before any v5 fetch on a larger fresh holdout. Docs recall improved to 61.5 percent, question recall stayed weak at 9.5 percent, and latency improved. The negative parts are published, not hidden.

Benchmark v6 was an infrastructure blocked negative, preregistered before the run, and was later completed as 33 of 56 with 23 errors and question recall 8.3 percent. The symptom question profile was bug dominated and the holdout was blocked by free tier caps. The negative is published.

Benchmark v7 used a fresh holdout of 54, preregistered before the run. Question recall was 43.3 percent (13/30), feature recall was 100 percent, the question miss rate was 65.2 percent, and the secondary profile is recorded with the run. That negative is published.

Benchmark v8 ran fresh across 103 rows in 16 repositories with zero promotions. The guard never fired in v8 historically. That negative is published; the V13 fresh holdout guard is confirmed by the preregistered rule (89 of 160, 55.6 percent).

The findings matrix has 22 findings, with 1 confirmed merged, 5 filed upstream (issues 1230, 1275, 1280, 1281, 1304), 14 self reported, and 2 historical. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned. Narrowing a claim in public is part of the evidence, not a failure to hide.

The approval gate lesson is concrete. Writes held with 0 GitHub writes, then approved resume executed exactly 1 mock write and 0 real GitHub writes. Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof, read back from GitHub.

## Highlights

1. Memory is only useful when read back verifies it. The closed loop makes correction durable and auditable.
2. Approval gates need proof at both ends: zero writes at the hold and exactly one write after approval.
3. Portal latency is real. A 5 second hedge with the winner disclosed beats a silent wait or an overstated Portal claim.
4. Honest negatives protect the claims that do hold. Weak question recall, blocked runs and a guard that never fired stay in the record.
5. Maintainer review improves the claim. F2 is narrower and truer after issue 1275 than before it.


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
