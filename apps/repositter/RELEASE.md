# Release

RepoSitter, Cortensor Hackathon #5 entry, updated Dec 19, 2026.

1. Repository: https://github.com/Godson-droid/repositter
2. Hosted dashboard, the default route: https://repositter-classify.onrender.com
3. Pages dashboard: https://godson-droid.github.io/repositter/
4. Hosted demo video: https://youtu.be/sZb9w1C5e04
5. DoraHacks BUIDL 51339: https://dorahacks.io/build/51339
6. Community PR 224: https://github.com/cortensor/community-projects/pull/224
7. SDK: `openminion==0.1.27`
8. Tests: 646 collected tests passing
9. Verifier: offline evidence verifier 28/28
10. CI green, deploy green, Pages green
11. Probes: live probe suite 108/108
12. Findings: 22 findings, F1 to F22

The hosted dashboard is live and is the default dashboard route. In default fast classify, Portal Gemma is configured first server side and the Gemini hedge starts after 5 seconds. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout. A genuine hosted Portal completion landed on 19 Dec 2026 in request 585f82e266c04223 in 71.753 seconds, completion chatcmpl-889, winner portal-gemma, portal_completion_achieved true, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict.

Earlier Gemini-carried calls and wait attempts are dated history only: a 9.965-second classify smoke on 18 Dec 2026, a 5.68-second classify and a 15.933-second quorum on 19 Dec 2026, three classify Gemini hedged wins around 65.7 to 66.3 seconds on 19 Dec 2026, and a Portal-wait quorum grace exceeded after 70.848 seconds on 19 Dec 2026 with Portal not counted. A Gemini fallback win, a hedged-out Portal, or a grace-exceeded Portal is not Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

This release state includes scan, classify, record and propose proof on SDK 0.1.27, with all stages proven. Approved resume executed exactly 1 mock write and 0 real GitHub writes. Portal Gemma is configured first server side for classify; Groq is not hosted, OpenRouter code is not configured on the hosted service, and current hosted routes are Portal Gemma plus Gemini. Portal evidence includes usable JSON at token budget 512 and 1024, empty output at 128, pipeline classify via Portal Gemma when the key is set, and subagent fallback (F21 and F22).

Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, separate from the historical November scratch label proof, read back from GitHub.

Quorum and chat: multi router quorum voting uses the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent and latency, shows ties instead of forcing a winner, and applies a deadline. Maintainer chat has multi turn memory and never writes. See `docs/QUORUM_CHAT.md` in the main repo.

Benchmarks and negatives: v4 scored 81.1 percent overall (73/90) with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.3 percent (13/30), and v8 ran 103 rows with zero promotions and the guard never fired. The v12 benchmark is a negative result: no promotion, with weak fresh-holdout performance and weak question recall. The negatives are published, not hidden. See `docs/BENCHMARK.md` and `docs/PREREGISTRATION.md` in the main repo.

V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly.

Findings: 22 numbered findings, 1 maintainer confirmed, 5 filed upstream, 14 self reported with local artifacts, and 2 historical. F9 is the maintainer confirmed finding through merged fix PR 815. F1 is a duplicate of existing issue 1157 and is not confirmed. The filed upstream mapping is the invented tool mechanism component of compound F19 as issue 1230, F2 as issue 1275, F7 as issue 1280, F4 and F8 as issue 1281, and F16 as issue 1304 only. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.

Findings arithmetic: five filed issues touch six finding labels because F4 and F8 share issue 1281 and the invented tool mechanism component of compound F19 is filed as issue 1230 while compound F19 remains in self reported bucket.

Relay: 624 chat completions averaging 17.96 seconds across the full 15 Nov 2026 to 18 Dec 2026 UTC window. OpenRouter ran cohere/north-mini-code:free in the November shakedown and Groq ran openai/gpt-oss-120b in later local runs; both are historical local routes, not current hosted routes. The 50 per day figure was the historical OpenRouter free tier cap, not a daily count.

Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, with November records soft deleted by confidence decay.

Nine visuals are in `docs/assets` in the main repo: proof at a glance, findings matrix, closed loop, hosted classify hedge, and dashboard desktop, triage, approval gate, findings and mobile views.

Zero external users. Proposed pricing is untested. No revenue is claimed. On 19 Dec 2026, Alex Chernysh replied declining a pilot for now, praised the honest benchmarks and human approval, gave RepoSitter its first GitHub star (star count 1), and added it to the Awesome Misfit Machines catalog: https://sipyourdrink-ltd.github.io/awesome-misfit-machines/ . That is not a pilot completion, user, revenue or pricing evidence.
