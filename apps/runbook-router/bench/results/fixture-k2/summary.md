# runbook-router bench

- generated: 2026-12-13T14:20:03+00:00
- backend: **fixture**
- selector k=2, capsule max_chars=6000, policy guard=on

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 0/9 | 3 |
| s8 | 8 | 21 | 11/11 | 11/11 | 0/21 | 10/10 | 0/11 | 0/21 | 6 |
| s20 | 20 | 26 | 14/14 | 14/14 | 0/26 | 12/12 | 0/14 | 0/26 | 10 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 9/9, route_hit_all 5/5, coverage mean 1.0, policy refusals 4, downgraded 0
- **s8**: passed 21/21, route_hit_all 11/11, coverage mean 0.955, policy refusals 10, downgraded 0
- **s20**: passed 26/26, route_hit_all 14/14, coverage mean 0.893, policy refusals 12, downgraded 0
