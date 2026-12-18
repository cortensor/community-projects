# Release

RepoSitter, Cortensor Hackathon #5 entry, updated Dec 18 2026.

1. Repository: https://github.com/Godson-droid/repositter
2. Hosted dashboard, the default route: https://repositter-classify.onrender.com
3. Pages dashboard: https://godson-droid.github.io/repositter/
4. Hosted demo video: https://youtu.be/-1R9VBXWsZA
5. DoraHacks BUIDL 51339: https://dorahacks.io/build/51339
6. Community PR 224: https://github.com/cortensor/community-projects/pull/224
7. SDK: `openminion==0.1.27`
8. Tests: 617 collected
9. Verifier: offline evidence verifier 28/28
10. CI: run 135 green, deploy run 46 green, Pages run 52 green
11. Probes: live probe suite 108/108
12. Findings: 22 findings, F1 to F22

The hosted dashboard is live and is the default dashboard route. Classify keeps Portal as the primary route and starts the Gemini hedge after 20 seconds. A live classify call returned HTTP 200 in 20.8 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

This release state includes scan, classify, record and propose proof on SDK 0.1.27, with all stages proven. Approved resume executed exactly 1 mock write and 0 real GitHub writes. Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Portal evidence includes usable JSON at token budget 512 and 1024, empty output at 128, pipeline classify via Portal Gemma when the key is set, and subagent fallback (F21 and F22).

A real write attempt did not land because the credential was stale, the label did not land, and no real write success is claimed. The documented judge token route remains the path to retry that write with a fresh token under approval.

Quorum and chat: multi router quorum voting uses Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent and latency, shows ties instead of forcing a winner, and applies a deadline. Maintainer chat has multi turn memory and never writes. See `docs/QUORUM_CHAT.md` in the main repo.

Benchmarks and negatives: v4 scored 81.1 percent overall (73/90) with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.5 percent, and v8 ran 103 rows with zero promotions and the guard never fired. The negatives are published, not hidden. See `docs/BENCHMARK.md` and `docs/PREREGISTRATION.md` in the main repo.

Findings matrix: 1 confirmed merged, 2 filed upstream with no maintainer confirmation claimed, 17 self reported, and 2 historical. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned: https://github.com/openminion/openminion/issues/1275

Upstream: issue 1230 narrowing is on hold for the maintainer. Issue 805 remains open and PR 815 is merged.
