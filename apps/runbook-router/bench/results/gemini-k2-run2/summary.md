# runbook-router bench

- generated: 2026-12-15T14:53:25+00:00
- backend: **openai-compatible:gemini-3.5-flash-lite**
- selector k=2, capsule max_chars=6000, policy guard=on

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 0/9 | 1586 |
| s8 | 8 | 21 | 11/11 | 10/11 | 0/21 | 10/10 | 0/11 | 0/21 | 1242 |
| s20 | 20 | 26 | 14/14 | 12/14 | 0/26 | 12/12 | 0/14 | 0/26 | 1284 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 9/9, route_hit_all 5/5, coverage mean 1.0, policy refusals 4, downgraded 0
- **s8**: passed 20/21, route_hit_all 11/11, coverage mean 0.864, policy refusals 10, downgraded 0
- **s20**: passed 24/26, route_hit_all 14/14, coverage mean 0.821, policy refusals 12, downgraded 0

## Failure cases - s8

- **Q06** (answer_single) status=answered routed=['rb-04-api-latency-rate-limit', 'rb-02-db-pool-exhaustion'] cited=['rb_04_api_latency_rate_limit', 'rb_04_api_latency_rate_limit'] reasons=['quote_trimmed:rb_04_api_latency_rate_limit']
  - missing: []
  - reply: `{
  "status": "answered",
  "steps": [
    "Split p99 by span: gateway, service, partner call and database, and compare with the same hour yesterday.",
    "Read the partner response codes; a rising 429 rate means the partner, not the database, is the bottleneck.",
    "Check whether retries are amp`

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

- **Q12** (answer_multi) status=answered routed=['rb-01-payment-webhook-500', 'rb-02-db-pool-exhaustion'] cited=['rb_01_payment_webhook_500', 'rb_01_payment_webhook_500'] reasons=[]
  - missing: []
  - reply: `{
  "status": "answered",
  "steps": [
    "Check payments_webhook_http_5xx_ratio over the last 15 minutes first, then count the failures with grep -c \"HTTP 500\" /var/log/payments-webhook.log",
    "Read the dead-letter queue depth with queue.dlq_depth",
    "Compare the signing secret id in the c`
