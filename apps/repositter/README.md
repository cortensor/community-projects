# RepoSitter

RepoSitter is a GitHub issue and pull request triage agent built on the OpenMinion SDK 0.1.27 for Cortensor Hackathon #5. It scans a repository, classifies issues and pull requests, records decisions in persistent memory, and proposes actions only through a human approval gate.

1. Repository: https://github.com/Godson-droid/repositter
2. Hosted dashboard, the default route: https://repositter-classify.onrender.com
3. Pages dashboard: https://godson-droid.github.io/repositter/
4. Demo video, 1:41: https://youtu.be/sZb9w1C5e04
5. DoraHacks BUIDL 51339: https://dorahacks.io/build/51339
6. Community PR 224: https://github.com/cortensor/community-projects/pull/224

## Closure state

646 collected tests passing. The offline evidence verifier passes 28/28. CI green, deploy green, and Pages green. The live probe suite passes 108/108.

The hosted dashboard is live and is the default dashboard route. In default fast classify, Portal Gemma is configured first server side and the Gemini hedge starts after 5 seconds. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout. A genuine hosted Portal completion landed on 19 Dec 2026 in request 585f82e266c04223 in 71.753 seconds, completion chatcmpl-889, winner portal-gemma, portal_completion_achieved true, gateway request gw-5db51578-d85f-4410-a391-620155919fba, HTTP 200 finish stop, 313 characters, category docs, priority medium, suggested label documentation, Gemini not started, fallback false, and health counted it in the verdict.

Earlier Gemini-carried calls and wait attempts are dated history only: a 9.965-second classify smoke on 18 Dec 2026, a 5.68-second classify and a 15.933-second quorum on 19 Dec 2026, three classify Gemini hedged wins around 65.7 to 66.3 seconds on 19 Dec 2026, and a Portal-wait quorum grace exceeded after 70.848 seconds on 19 Dec 2026 with Portal not counted. A Gemini fallback win, a hedged-out Portal, or a grace-exceeded Portal is not Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

## What it does

RepoSitter scans open issues and pull requests in a target repository, classifies each new item with a typed `TriageReport`, records the decision in persistent memory so later runs skip or recall it, and proposes labels or comments only through an approval gate. It never writes to GitHub without human approval.

Portal Gemma is configured first server side for classify, with Gemini as the hosted hedge fallback; Groq is not hosted and OpenRouter code is not configured on the hosted service. Current hosted routes are Portal Gemma plus Gemini. Completion mode uses max_tokens 768, an 80-second hedge, and an 88-second provider timeout, and its landed request 585f82e266c04223 completed in 71.753 seconds as chatcmpl-889 with Gemini not started. In default fast classify on the hosted dashboard, the Gemini hedge starts after 5 seconds.

Multi router quorum classify votes the configured routes (hosted: Portal Gemma plus Gemini) independently and concurrently, preserves dissent, records ties instead of silently overwriting them, and supports deadline mode. Maintainer chat has multi turn memory, answers from recorded decisions, compares views and adds correction notes to the quorum chat flow, and never executes a write.

The interactive dashboard is live on the hosted route by default. The hosted demo video is public at https://youtu.be/sZb9w1C5e04

## Setup

1. Clone https://github.com/Godson-droid/repositter
2. Install the pinned SDK from `requirements.txt`, which pins `openminion==0.1.27`.
3. Copy `config/agents.example.json` into your local config and set your Portal key for the configured-first classify route. Keep the key local.
4. For judge setup with your own key or token, use the documented judge token route in `scripts/judge_setup.py` and JUDGE.md in the source repo.
5. Configure GitHub read access, then run the documented triage flow.

## SDK workflow

Scan is deterministic and skips anything already recorded in memory. Classify configures Portal Gemma first server side with typed output, a full route-attempt ledger on every response, and a disclosed fallback. Record writes decisions to persistent memory with retry and read back verification. Propose holds writes with 0 GitHub writes, then approved resume executed exactly 1 mock write and 0 real GitHub writes.

Current real write proof: one approved bug label landed on scratch issue 1 on 19 Dec 2026, event 39928911846, separate from the historical November scratch label proof, read back from GitHub.

## Working example

Open the hosted dashboard and run classify, quorum, chat and the closed loop live. The dashboard shows the typed verdict, the quorum votes with dissent preserved, the correction learning step, and the approval gate holding the proposed write. The dashboard Portal completion toggle is labelled "Wait for Portal completion".

## Benchmarks and negatives

Benchmark v4 is frozen at 81.1 percent accuracy (73/90), with feature recall 95.0 percent (19/20), under its stated leakage caveats. Benchmark v5 is a mixed negative: docs recall improved to 61.5 percent, question recall stayed weak at 35.0 percent, and the earlier feature recall gain was largely leakage. The v12 benchmark is a negative result: no promotion, with weak fresh-holdout performance and weak question recall.

V13 guard confirmation, preregistered before fetch, ran 160 fresh rows across 16 repositories with no organisation overlap: current v10 with the question intent guard scored 89 of 160 (55.6 percent) against legacy guard off 86 of 160, prior default 83 of 160 and keyword 82 of 160. Question hits held at 11 of 20 while question false positives fell from 22 to 17, paired discordant 3 to 0, so the preregistered decision rule confirms the guard. Absolute accuracy stays modest and feature recall is 41.8 percent, stated plainly.

## Findings

The findings matrix has 22 numbered findings: 1 maintainer confirmed, 5 filed upstream, 14 self reported with local artifacts, and 2 historical. F9 is the maintainer confirmed finding through merged fix PR 815. F1 is a duplicate of existing issue 1157 and is not confirmed. The filed upstream mapping is the invented tool mechanism component of compound F19 as issue 1230, F2 as issue 1275, F7 as issue 1280, F4 and F8 as issue 1281, and F16 as issue 1304 only. F19 is a compound finding covering the daily token wall, search not census, and invented tool mechanism; the tool name leak is the invented tool mechanism component of compound F19 filed as issue 1230, not the whole F19 finding. No maintainer confirmation is claimed for the filed items.

Findings arithmetic: five filed issues touch six finding labels because F4 and F8 share issue 1281 and the invented tool mechanism component of compound F19 is filed as issue 1230 while compound F19 remains in self reported bucket.

## Relay and memory records

Relay: 624 chat completions averaging 17.96 seconds across the full 15 Nov 2026 to 18 Dec 2026 UTC window. OpenRouter ran cohere/north-mini-code:free in the November shakedown and Groq ran openai/gpt-oss-120b in later local runs; both are historical local routes, not current hosted routes. The 50 per day figure was the historical OpenRouter free tier cap, not a daily count.

Memory records are two separate records: run 00 recorded issue 759 on 15 Nov 2026 and a later probe scan skipped it as already triaged; the store dump queried 16 Dec 2026 holds the later PR 1202 record, with November records soft deleted by confidence decay.

## Visuals, market and external relevance

Nine visuals are in `docs/assets` in the main repo: proof at a glance, findings matrix, closed loop, hosted classify hedge, and dashboard desktop, triage, approval gate, findings and mobile views.

Zero external users so far. Proposed pricing is $9 per repository per month and $29 for a team, and it is untested. This is a proposal, not validated revenue. On 19 Dec 2026, Alex Chernysh replied declining a pilot for now, praised the honest benchmarks and human approval, gave RepoSitter its first GitHub star (star count 1), and added it to the Awesome Misfit Machines catalog: https://sipyourdrink-ltd.github.io/awesome-misfit-machines/ . That is not a pilot completion, user, revenue or pricing evidence.
