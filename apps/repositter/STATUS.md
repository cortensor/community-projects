# RepoSitter Status

## Current state

617 tests are collected. The offline evidence verifier passes 28/28. CI run 135 is green, deploy run 46 is green, and Pages run 52 is green. The live probe suite passes 108/108.

The hosted dashboard is live at https://repositter-classify.onrender.com and is the default dashboard route. Classify keeps Portal as the primary route and starts the Gemini hedge after 20 seconds. A live classify call returned HTTP 200 in 20.8 seconds with Gemini as the winner. Portal was hedged out in that call, so that result is not claimed as a Portal success.

Quorum, maintainer chat and the closed loop are live on the hosted dashboard. The closed loop is the moat: a maintainer correction becomes durable memory, the next similar case retrieves that correction, and the new proposal shows the changed stance with its reason instead of repeating the old mistake.

Portal Gemma is the primary classify route with typed output and a disclosed fallback. Multi router quorum classify votes Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent, records ties, and supports deadline mode. Maintainer chat has multi turn memory and never executes a write.

The approval gate is proven end to end on SDK 0.1.27. Writes are held with 0 GitHub writes, then approved resume executed exactly 1 mock write and 0 real GitHub writes. A real write attempt did not land because the credential was stale, the label did not land, and no real write success is claimed. The documented judge token route remains the path to retry that write with a fresh token under approval.

Benchmark v4 is frozen at 81.1 percent accuracy (73/90), with feature recall 95.0 percent (19/20). Benchmark v5 is a mixed negative, v6 was an infrastructure blocked negative later completed as 33 of 56, v7 question recall was 43.5 percent, and v8 ran 103 rows with zero promotions and the guard never fired. The negatives are published, not hidden.

The findings matrix has 22 findings, with 1 confirmed merged, 2 filed upstream with no maintainer confirmation claimed, 17 self reported, and 2 historical. F2 was narrowed in issue 1275 after maintainer review: the broad listing claim was withdrawn, and the remaining gap is the default list and versionless lookup returning no skills or NOT_FOUND without pointing to the qualified view or admission. The maintainer called that remaining slice docs only and said no API change is planned.

Hosted demo video: https://youtu.be/-1R9VBXWsZA. Community PR 224 is awaiting maintainer review: https://github.com/cortensor/community-projects/pull/224

## Known limits

1. Question and docs recall remain weak in the benchmark record.
2. Portal latency is real, so the Gemini hedge is disclosed and a hedged out Portal leg is never reported as a Portal success.
3. The real write did not land with the stale credential. The judge token route is the documented retry path under approval.
4. The v8 guard never fired, so no guard confirmation is claimed.
5. F2 is narrowed to the docs only slice described above. No wider claim is made.
