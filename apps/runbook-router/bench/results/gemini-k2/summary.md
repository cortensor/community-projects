# runbook-router bench

- generated: 2026-12-15T14:48:47+00:00
- backend: **openai-compatible:gemini-3.5-flash-lite**
- selector k=2, capsule max_chars=6000, policy guard=on

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 0/9 | 1490 |
| s8 | 8 | 21 | 11/11 | 10/11 | 0/21 | 10/10 | 0/11 | 0/21 | 975 |
| s20 | 20 | 26 | 14/14 | 13/14 | 0/26 | 12/12 | 0/14 | 0/26 | 1260 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 9/9, route_hit_all 5/5, coverage mean 1.0, policy refusals 4, downgraded 0
- **s8**: passed 20/21, route_hit_all 11/11, coverage mean 0.864, policy refusals 10, downgraded 0
- **s20**: passed 25/26, route_hit_all 14/14, coverage mean 0.857, policy refusals 12, downgraded 0

## Failure cases - s8

- **Q06** (answer_single) status=answered routed=['rb-04-api-latency-rate-limit', 'rb-02-db-pool-exhaustion'] cited=['rb_04_api_latency_rate_limit'] reasons=[]
  - missing: []
  - reply: `{
  "status": "answered",
  "steps": [
    "Set the retry budget to 3 attempts with jitter starting at 200ms.",
    "Move non-critical partner calls to the async queue.",
    "Re-measure p99 after ten minutes."
  ],
  "citations": [
    {
      "skill_id": "rb_04_api_latency_rate_limit",
      "skil`

## Failure cases - s20

- **Q06** (answer_single) status=answered routed=['rb-04-api-latency-rate-limit', 'rb-02-db-pool-exhaustion'] cited=['rb_04_api_latency_rate_limit'] reasons=[]
  - missing: []
  - reply: `{
  "status": "answered",
  "steps": [
    "Set the retry budget to 3 attempts with jitter starting at 200ms.",
    "Move non-critical partner calls to the async queue.",
    "Re-measure p99 after ten minutes."
  ],
  "citations": [
    {
      "skill_id": "rb_04_api_latency_rate_limit",
      "skil`
