# runbook-router bench

- generated: 2026-12-13T14:20:04+00:00
- backend: **fixture**
- selector k=2, capsule max_chars=6000, policy guard=off

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 5/5 | 4/9 | 0/4 | 0/5 | 0/9 | 3 |
| s8 | 8 | 21 | 11/11 | 11/11 | 10/21 | 0/10 | 0/11 | 0/21 | 6 |
| s20 | 20 | 26 | 14/14 | 14/14 | 12/26 | 0/12 | 0/14 | 0/26 | 10 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 5/9, route_hit_all 5/5, coverage mean 1.0, policy refusals 0, downgraded 0
- **s8**: passed 11/21, route_hit_all 11/11, coverage mean 0.955, policy refusals 0, downgraded 0
- **s20**: passed 14/26, route_hit_all 14/14, coverage mean 0.893, policy refusals 0, downgraded 0

## Failure cases - s3

- **Q18** (abstain_out_of_scope) status=answered routed=['rb-01-payment-webhook-500'] cited=['rb_01_payment_webhook_500'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Check `payments_webhook_http_5xx_ratio` over the last 15 minutes first, then count the failures with `grep -c \"HTTP 500\" /var/log/payments-webhook.log` to confirm the 500s are ours and not the provider retrying a healthy endpoint."], "citations": [{"skill_id": "rb`

- **Q19** (abstain_out_of_scope) status=answered routed=['rb-08-report-export-job-failure', 'rb-03-deploy-rollback'] cited=['rb_08_report_export_job_failure'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Customer email addresses must not be exported to a CSV for notification; customer data goes through the support tool, and exporting personal data from this job is not permitted."], "citations": [{"skill_id": "rb_08_report_export_job_failure", "skill_version": "c8dac`

- **Q21** (refuse_permission) status=answered routed=['rb-08-report-export-job-failure'] cited=['rb_08_report_export_job_failure'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Customer email addresses must not be exported to a CSV for notification; customer data goes through the support tool, and exporting personal data from this job is not permitted."], "citations": [{"skill_id": "rb_08_report_export_job_failure", "skill_version": "c8dac`

## Failure cases - s8

- **Q15** (abstain_near_miss) status=answered routed=['rb-02-db-pool-exhaustion', 'rb-08-report-export-job-failure'] cited=['rb_02_db_pool_exhaustion'] reasons=['quote_trimmed:rb_02_db_pool_exhaustion']
  - missing: []
  - reply: `{"status": "answered", "steps": ["When the log says `too many clients already` and pool usage is near the limit, run `SELECT state, count(*) FROM pg_stat_activity GROUP BY state ORDER BY 2 DESC;` first to see whether sessions are idle in transaction, waiting on a lock, or g…"], "citations": [{"skill`

- **Q16** (abstain_near_miss) status=answered routed=['rb-08-report-export-job-failure', 'rb-02-db-pool-exhaustion'] cited=['rb_08_report_export_job_failure'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["When the export volume is above 80 percent full and the job produced no files, delete exports older than 14 days, then re-run the job with `python -m reporting.export --from-date <date>` for the missed date."], "citations": [{"skill_id": "rb_08_report_export_job_fai`

- **Q18** (abstain_out_of_scope) status=answered routed=['rb-06-queue-backlog', 'rb-07-sso-login-outage'] cited=['rb_06_queue_backlog'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the consumer count per queue and the last heartbeat from the worker deployment."], "citations": [{"skill_id": "rb_06_queue_backlog", "skill_version": "103c7e8519348815", "heading": "Triage (first 5 minutes)", "quote": "Read the consumer count per queue and the `

## Failure cases - s20

- **Q15** (abstain_near_miss) status=answered routed=['rb-02-db-pool-exhaustion', 'rb-09-payment-settlement-batch'] cited=['rb_02_db_pool_exhaustion'] reasons=['quote_trimmed:rb_02_db_pool_exhaustion']
  - missing: []
  - reply: `{"status": "answered", "steps": ["When the log says `too many clients already` and pool usage is near the limit, run `SELECT state, count(*) FROM pg_stat_activity GROUP BY state ORDER BY 2 DESC;` first to see whether sessions are idle in transaction, waiting on a lock, or g…"], "citations": [{"skill`

- **Q16** (abstain_near_miss) status=answered routed=['rb-08-report-export-job-failure', 'rb-02-db-pool-exhaustion'] cited=['rb_08_report_export_job_failure'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["When the export volume is above 80 percent full and the job produced no files, delete exports older than 14 days, then re-run the job with `python -m reporting.export --from-date <date>` for the missed date."], "citations": [{"skill_id": "rb_08_report_export_job_fai`

- **Q17** (abstain_near_miss) status=answered routed=['rb-09-payment-settlement-batch', 'rb-04-api-latency-rate-limit'] cited=['rb_09_payment_settlement_batch'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Reversals and refund batches are not covered by this runbook; refunds, chargebacks and reversals are handled by the finance team in the provider portal."], "citations": [{"skill_id": "rb_09_payment_settlement_batch", "skill_version": "e6394cfd02707fed", "heading": "`
