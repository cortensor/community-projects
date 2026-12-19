# RepoSitter

RepoSitter is a GitHub issue and pull request triage agent built on the OpenMinion SDK 0.1.27 for Cortensor Hackathon #5. It scans a repository, classifies issues and pull requests, records decisions in persistent memory, and proposes actions only through a human approval gate.

1. Repository: https://github.com/Godson-droid/repositter
2. Hosted dashboard, the default route: https://repositter-classify.onrender.com
3. Pages dashboard: https://godson-droid.github.io/repositter/
4. Demo video, 1:41: https://youtu.be/sZb9w1C5e04
5. DoraHacks BUIDL 51339: https://dorahacks.io/build/51339
6. Community PR 224: https://github.com/cortensor/community-projects/pull/224

## Closure state

646 tests are collected. The offline evidence verifier passes 28/28. CI green, deploy green, and Pages green. The live probe suite passes 108/108.

The hosted dashboard is live and is the default dashboard route. Classify configures Portal Gemma first server side and starts the Gemini hedge after 5 seconds. A live classify call returned HTTP 200 in 9.965 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

## What it does

RepoSitter scans open issues and pull requests in a target repository, classifies each new item with a typed `TriageReport`, records the decision in persistent memory so later runs skip or recall it, and proposes labels or comments only through an approval gate. It never writes to GitHub without human approval.

Portal Gemma is configured first server side for classify; Groq is not hosted, OpenRouter code is not configured on the hosted service, and no hosted Portal completion is claimed. Cortensor Portal Gemma is configured first (gemma4, token limit 512, retrying at 1024 if needed), with typed classification and a disclosed fallback. On the hosted dashboard the Gemini hedge starts after 5 seconds.

Multi router quorum classify votes the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent, records ties instead of silently overwriting them, and supports deadline mode. Maintainer chat has multi turn memory, answers from recorded decisions, compares views and adds correction notes to the quorum chat flow, and never executes a write.

The interactive dashboard is live on the hosted route by default. The hosted demo video is public at https://youtu.be/sZb9w1C5e04

## Setup

1. Clone https://github.com/Godson-droid/repositter
2. Install the pinned SDK from `requirements.txt`, which pins `openminion==0.1.27`.
3. Copy `config/agents.example.json` into your local config and set your Portal key for the configured-first classify route. Keep the key local.
4. For judge setup with your own key or token, use the documented judge token route in `scripts/judge_setup.py` and JUDGE.md in the source repo.
5. Configure GitHub read access, then run the documented triage flow.

## SDK workflow

Scan is deterministic and skips anything already recorded in memory. Classify configures Portal Gemma first server side with typed output and a disclosed fallback. Record writes decisions to persistent memory with retry and read back verification. Propose holds writes with 0 GitHub writes, then approved resume executed exactly 1 mock write and 0 real GitHub writes.

Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof, read back from GitHub.

## Working example

Open the hosted dashboard and run classify, quorum, chat and the closed loop live. The dashboard shows the typed verdict, the quorum votes with dissent preserved, the correction learning step, and the approval gate holding the proposed write.

## Benchmarks and negatives

Benchmark v4 is frozen at 81.1 percent accuracy (73/90), with feature recall 95.0 percent (19/20), up from v1 at 68.9 percent and the keyword baseline at 52.2 percent. The frozen 36 subset scored 70.0 percent with feature recall 45.0 percent. Question and docs recall remain weak.

Benchmark v5 is a mixed negative: docs recall improved to 61.5 percent, question recall stayed weak at 9.5 percent, and latency improved. Benchmark v6 was an infrastructure blocked negative and was later completed as 33 of 56, with 23 errors. Benchmark v7 question recall was 43.3 percent (13/30) with a question miss rate of 65.2 percent. Benchmark v8 ran 103 rows in 16 repositories with zero promotions and the guard never fired, so no guard confirmation is claimed. The negatives are published, not hidden.

## Findings

The findings matrix has 22 findings, with 1 confirmed merged, 5 filed upstream (1230, 1275, 1280, 1281, 1304), 14 self reported, and 2 historical. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is that the default list and versionless lookup return no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned, so RepoSitter claims no more than that narrowed gap: https://github.com/openminion/openminion/issues/1275


## Update Dec 19, 2026: visuals, market, fallback, question guard

646 tests are collected. Visuals are in `docs/assets` in the main repo (proof at a glance, findings matrix, closed loop, hosted classify hedge; index https://github.com/Godson-droid/repositter/blob/main/docs/VISUALS.md) and shown on DoraHacks BUIDL 51339. Market and proposed pricing are in https://github.com/Godson-droid/repositter/blob/main/docs/MARKET_AND_PRICING.md (proposed pricing, not claimed revenue). Portal fallback is disclosed when the subagent route produces a report, and a question guard is included, along with silent no-op and secret hardening.


## Consistency update Dec 19, 2026

Findings remain 22 numbered findings: F9 is the maintainer confirmed finding through merged fix PR 815; 5 filed upstream including F16 as issue 1304, 14 self reported with local artifacts, and 2 historical. F1 is a duplicate of existing issue 1157 and is not confirmed.


Consistency update, 19 Dec 2026: current proof wording is 646 collected tests passing. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding.

Relay: 624 chat completions averaging 17.96 seconds, window 15 Nov 2026 to 18 Dec 2026 UTC.

Portal timings together: fast dated calls were 9.965s classify smoke on 18 Dec 2026 and 5.68s classify plus 15.933s quorum on 19 Dec 2026, carried by Gemini; Portal completion wait attempts were three classify Gemini hedged wins around 65.7 to 66.3 seconds and a Portal-wait quorum grace exceeded after 70.848 seconds, Portal was not counted, and no hosted Portal completion is claimed.

Historical local route labels: OpenRouter and Groq are historical local routes, not current hosted routes; current hosted routes are Portal plus Gemini.

Filed upstream issues: https://github.com/openminion/openminion/issues/1230 https://github.com/openminion/openminion/issues/1275 https://github.com/openminion/openminion/issues/1280 https://github.com/openminion/openminion/issues/1281 https://github.com/openminion/openminion/issues/1304

## Video

https://youtu.be/sZb9w1C5e04

Update Dec 19, 2026: RepoSitter main 58059b7, CI 145 green. Render and Pages dashboards read back 646, v6 completed 33 of 56 with 23 errors counted wrong, current video https://youtu.be/sZb9w1C5e04. Quorum grace 15 seconds is live inside the 90 second ceiling; live quorum 200 in 15.933 seconds, closed loop 200 in 15.899 seconds, pending Portal recorded grace exceeded, not success or dissent. Review deductions closed and unclosable: https://github.com/Godson-droid/repositter/blob/main/docs/REVIEW_DEDUCTIONS_CLOSURE.md Zero external users, revenue and stars stated plainly.


## V13 guard confirmation

V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly. Findings: 1 confirmed merged, 5 filed upstream, 14 self reported, 2 historical. F1 is a duplicate, issue 1157. No hosted Portal success is claimed. Current test count is 646.


Consistency update, 19 Dec 2026: filed upstream mapping is F19 mechanism issue 1230, F2 issue 1275, F7 issue 1280, F4 and F8 issue 1281, and F16 issue 1304 only. Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, November records soft deleted by confidence decay. Relay pairing: OpenRouter ran cohere/north-mini-code:free in the November shakedown, Groq ran openai/gpt-oss-120b in later local runs, both historical and not hosted; current hosted route is Portal Gemma plus Gemini. Relay total is 624 chat completions across the full 15 Nov to 18 Dec 2026 UTC window averaging 17.96 seconds; the 50 per day figure was the historical OpenRouter free tier cap, not a daily count.


Portal completion update, 19 Dec 2026: a genuine hosted Portal completion landed, request 585f82e266c04223, winner portal-gemma, portal_completion_achieved true, 71.753 seconds, completion chatcmpl-889, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters at max_tokens 768, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict. Earlier fast calls and wait attempts carried by Gemini remain dated history. Current demo video: https://youtu.be/sZb9w1C5e04
