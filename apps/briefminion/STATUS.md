# BriefMinion status

## Status

Active. Submitted to Cortensor Hackathon #5 on DoraHacks
(https://dorahacks.io/build/51475) on 21 Nov 2026. Source:
https://github.com/andiPangeranm142/briefminion. Demo video:
https://www.youtube.com/watch?v=ZRCa3G2ygYE

Two live runs are on record: the filmed run of 21 Nov 2026 on
"decentralized AI inference" (completed with deterministic fallbacks after
the free-tier quota ran out) and a second independent run of 10 Dec 2026
on "AI safety regulation" (501.9 s, zero fallbacks, 4 articles dated
7-9 Dec 2026). Briefs and run records live in the source repository under
`docs/examples/`.

## Roadmap

- Run the workflow against Cortensor Portal once a Portal key is
  available, and record the run the same way as the OpenRouter runs.
- Re-check the building-block findings against a newer OpenMinion SDK
  release and note which findings still hold.
- File the strongest SDK findings upstream once the OpenMinion team has
  had a chance to acknowledge them.

## Known issues

- The Cortensor Portal route is config-verified only. It has not been
  run live, because no Portal key was available during the hackathon.
- Live runs depend on a free-tier model. Rate limits are retried with
  backoff, and a deterministic fallback completes the run if the model
  step fails, but a live run can still be cut short by quota.
- The SDK is pinned at openminion==0.1.22, the release the findings were
  observed on. Newer releases have not been re-verified yet.
- The interface is a CLI. There is no hosted demo; the demo video and the
  recorded run evidence stand in for one.
