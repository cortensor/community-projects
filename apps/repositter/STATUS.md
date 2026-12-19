# RepoSitter Status

## Current state

646 collected tests passing. The offline evidence verifier passes 28/28. CI green, deploy green, and Pages green. The live probe suite passes 108/108.

The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. In default fast classify, Portal Gemma is configured first server side and the Gemini hedge starts after 5 seconds. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout. A genuine hosted Portal completion landed on 19 Dec 2026 in request 585f82e266c04223 in 71.753 seconds, completion chatcmpl-889, winner portal-gemma, portal_completion_achieved true, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict.

Earlier Gemini-carried calls and wait attempts are dated history only: a 9.965-second classify smoke on 18 Dec 2026, a 5.68-second classify and a 15.933-second quorum on 19 Dec 2026, three classify Gemini hedged wins around 65.7 to 66.3 seconds on 19 Dec 2026, and a Portal-wait quorum grace exceeded after 70.848 seconds on 19 Dec 2026 with Portal not counted. A Gemini fallback win, a hedged-out Portal, or a grace-exceeded Portal is not Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

Portal Gemma is configured first server side for classify with typed output and a disclosed Gemini hosted hedge fallback; Groq is not hosted and OpenRouter code is not configured on the hosted service. Current hosted routes are Portal Gemma plus Gemini. Multi router quorum classify votes the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent, records ties, and supports deadline mode. Maintainer chat has multi turn memory and never executes a write.

The approval gate is proven end to end on SDK 0.1.27. Writes are held with 0 GitHub writes, then approved resume executed exactly 1 mock write and 0 real GitHub writes. Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, event 39928911846, separate from the historical November scratch label proof, read back from GitHub.

Benchmark v4 is frozen at 81.1 percent accuracy (73/90), with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.3 percent (13/30), and v8 ran 103 rows with zero promotions and the guard never fired. The v12 benchmark is a negative result: no promotion, with weak fresh-holdout performance and weak question recall. The negatives are published, not hidden.

V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly.

The findings matrix has 22 numbered findings: 1 maintainer confirmed, 5 filed upstream, 14 self reported with local artifacts, and 2 historical. F9 is the maintainer confirmed finding through merged fix PR 815. F1 is a duplicate of existing issue 1157 and is not confirmed. The filed upstream mapping is the invented tool mechanism component of compound F19 as issue 1230, F2 as issue 1275, F7 as issue 1280, F4 and F8 as issue 1281, and F16 as issue 1304 only. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.

Findings arithmetic: five filed issues touch six finding labels because F4 and F8 share issue 1281 and the invented tool mechanism component of compound F19 is filed as issue 1230 while compound F19 remains in self reported bucket.

Hosted demo video: https://youtu.be/sZb9w1C5e04. Community PR 224 is awaiting maintainer review: https://github.com/cortensor/community-projects/pull/224

## Relay and memory records

Relay: 624 chat completions averaging 17.96 seconds across the full 15 Nov 2026 to 18 Dec 2026 UTC window. OpenRouter ran cohere/north-mini-code:free in the November shakedown and Groq ran openai/gpt-oss-120b in later local runs; both are historical local routes, not current hosted routes. The 50 per day figure was the historical OpenRouter free tier cap, not a daily count.

Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, with November records soft deleted by confidence decay.

## Known limits

1. Question and docs recall remain weak in the benchmark record.
2. Portal latency is real, so the Gemini hedge is disclosed and a hedged out Portal leg is never reported as a Portal success.
3. Current real write proof is scoped: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof.
4. The v8 guard never fired historically; the V13 fresh holdout guard is confirmed by the preregistered rule (89 of 160, 55.6 percent).
5. F2 is narrowed to the docs only slice described above. No wider claim is made.
6. Zero external users and no revenue; proposed pricing is untested.

Nine visuals are in `docs/assets` in the main repo: proof at a glance, findings matrix, closed loop, hosted classify hedge, and dashboard desktop, triage, approval gate, findings and mobile views. Pricing is proposed and untested in MARKET_AND_PRICING.md in the main repo.

Source repo main is at 58059b7 with CI run 145 green, and DoraHacks BUIDL 51339 is live.
